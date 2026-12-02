import re
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
import structlog

from . import metrics
from .agent import Agent
from .approvals import ApprovalStore
from .audit import AuditLog
from .config import Settings, get_settings
from .executor import ToolExecutor
from .llm import Provider, build_provider
from .logging_setup import get_logger, setup_logging
from .policy import Policy, PolicyError
from .ratelimit import TokenBucket
from .security import AuthError, User, UserStore, decode_token, issue_token
from .telemetry import current_trace_id, setup_tracing, tracer
from .tool_schemas import WRITE_TOOLS

log = get_logger()
_RID = re.compile(r"^[\w\-]{8,64}$")


class NullManager:
    """Used only if Worker B's MCPManager is unavailable."""
    async def start(self): ...
    async def stop(self): ...
    async def list_tools(self): return []
    async def call_tool(self, name, args): return {"ok": False, "data": None, "error": "no MCP manager", "latency_ms": 0.0}


def _default_manager():
    try:
        from app.mcp_client.manager import MCPManager
        return MCPManager()
    except ImportError:
        return NullManager()


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)


class Decide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool


def create_app(settings: Settings | None = None, manager=None, provider: Provider | None = None) -> FastAPI:
    s = settings or get_settings()
    setup_logging()
    setup_tracing()
    from pathlib import Path
    Path(s.db_path).parent.mkdir(parents=True, exist_ok=True)
    mgr = manager or _default_manager()
    policy, audit = Policy(s.policy_path), AuditLog(s.db_path)
    approvals, users = ApprovalStore(s.db_path), UserStore(s)
    limiter = TokenBucket(s.rate_limit_per_min)
    executor = ToolExecutor(s, mgr, policy, audit)
    agent = Agent(s, mgr, policy, executor, approvals, provider or build_provider(s))

    @asynccontextmanager
    async def lifespan(app):
        await mgr.start()
        yield
        await mgr.stop()

    app = FastAPI(title="MCP Security Gateway", lifespan=lifespan)
    app.state.audit, app.state.approvals, app.state.policy = audit, approvals, policy
    app.state.executor, app.state.agent, app.state.limiter = executor, agent, limiter

    @app.middleware("http")
    async def request_ctx(request: Request, call_next):
        rid = request.headers.get("X-Request-ID", "")
        rid = rid if _RID.match(rid) else uuid.uuid4().hex
        request.state.rid = rid
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=rid)
        with tracer().start_as_current_span(f"{request.method} {request.url.path}"):
            structlog.contextvars.bind_contextvars(trace_id=current_trace_id())
            try:
                resp = await call_next(request)
            except Exception as e:
                log.error("unhandled", err=type(e).__name__)
                resp = JSONResponse({"error": "internal error", "request_id": rid}, 500)
        resp.headers["X-Request-ID"] = rid
        route = getattr(request.scope.get("route"), "path", "unmatched")  # template, not raw path: bounded cardinality
        metrics.HTTP_REQUESTS.labels(request.method, route, str(resp.status_code)).inc()
        return resp

    def err(request, status, msg):
        return JSONResponse({"error": msg, "request_id": getattr(request.state, "rid", "")}, status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request, exc):
        return err(request, exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _val(request, exc):
        msg = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
        return err(request, 422, f"validation error: {msg}")

    def current_user(request: Request) -> User:
        h = request.headers.get("Authorization", "")
        if not h.lower().startswith("bearer "):
            metrics.AUTH_FAILURES.labels(reason="missing").inc()
            raise HTTPException(401, "missing bearer token")
        try:
            user = decode_token(s, h[7:].strip(), users)
        except AuthError as e:
            metrics.AUTH_FAILURES.labels(reason=e.reason).inc()
            log.warning("auth_failed", reason=e.reason)
            raise HTTPException(401, "invalid or expired token")
        if not limiter.allow(user.username):
            metrics.RATE_LIMITED.inc()
            raise HTTPException(429, "rate limit exceeded")
        request.state.user = user
        return user

    def admin_only(user: User = Depends(current_user)) -> User:
        if user.role != "admin":
            raise HTTPException(403, "admin only")
        return user

    @app.post("/auth/login")
    async def login(body: Login, request: Request):
        ip = request.client.host if request.client else "?"
        if not limiter.allow("ip:" + ip):
            metrics.RATE_LIMITED.inc()
            raise HTTPException(429, "rate limit exceeded")
        user = users.verify(body.username, body.password)
        if not user:
            metrics.AUTH_FAILURES.labels(reason="bad_credentials").inc()
            audit.record(request_id=request.state.rid, user=body.username[:64], tool="auth.login",
                         decision="deny", status="denied", error="bad credentials", via="api")
            log.warning("login_failed")
            raise HTTPException(401, "invalid credentials")
        return {"access_token": issue_token(s, user)}

    @app.get("/me")
    async def me(user: User = Depends(current_user)):
        return {"username": user.username, "role": user.role}

    async def _tools(user: User) -> list[dict]:
        allowed = policy.allowed_tools(user.role)
        out = []
        for t in await mgr.list_tools():
            if t["name"] in allowed:
                out.append({**t, "write": t["name"] in WRITE_TOOLS, "policy": allowed[t["name"]]})
        return out

    @app.get("/tools")
    async def tools(user: User = Depends(current_user)):
        return await _tools(user)

    @app.get("/services")
    async def services(user: User = Depends(current_user)):
        by: dict[str, list[str]] = {}
        for t in await mgr.list_tools():
            by.setdefault(t.get("server", "?"), []).append(t["name"])
        return [{"name": k, "tools": v} for k, v in sorted(by.items())]

    @app.post("/chat")
    async def chat(body: ChatIn, request: Request, user: User = Depends(current_user)):
        return await agent.run(user, body.message, request.state.rid)

    def _public(a: dict) -> dict:
        args = dict(a["args"])
        if "body" in args:
            args["body"] = str(args["body"])[:200]  # preview for the approver
        return {**a, "args": args}

    @app.get("/approvals")
    async def list_approvals(user: User = Depends(current_user)):
        rows = approvals.list(None if policy.can_approve(user.role) else user.username)
        return [_public(a) for a in rows]

    @app.post("/approvals/{aid}/decide")
    async def decide(aid: str, body: Decide, request: Request, user: User = Depends(current_user)):
        if not policy.can_approve(user.role):
            raise HTTPException(403, "not an approver")
        a = approvals.get(aid)
        if not a:
            raise HTTPException(404, "approval not found")
        if a["username"] == user.username and user.role != "admin":
            raise HTTPException(403, "cannot approve your own request")
        if not approvals.decide(aid, body.approve, user.username):
            raise HTTPException(409, f"approval already {a['status']}")
        rid = request.state.rid
        audit.record(request_id=rid, user=user.username, role=user.role, tool=a["tool"], args=a["args"],
                     decision="approved" if body.approve else "rejected", status="decided",
                     error=f"approval_id={aid}", via="approval")
        if not body.approve:
            return {"id": aid, "status": "rejected"}
        requester = User(a["username"], a["role"])
        if policy.action(requester.role, a["tool"]) == "deny":
            approvals.finish(aid, "failed", "policy now denies")
            raise HTTPException(403, "policy no longer permits this tool")
        o = await executor.execute(requester, a["tool"], a["args"], rid, decision="approved", via="approval")
        approvals.finish(aid, "executed" if o.ok else "failed", o.error or "ok")
        return {"id": aid, "status": "executed" if o.ok else "failed", "latency_ms": round(o.latency_ms, 1),
                "error": o.error}

    @app.get("/audit")
    async def get_audit(limit: int = 100, user: User = Depends(admin_only)):
        return audit.list(max(1, min(limit, 500)))

    @app.get("/policy")
    async def get_policy(user: User = Depends(current_user)):
        return policy.doc

    @app.put("/policy")
    async def put_policy(doc: dict, user: User = Depends(admin_only)):
        try:
            new = policy.update(doc)
        except PolicyError as e:
            raise HTTPException(422, str(e))
        audit.record(user=user.username, role=user.role, tool="policy.update", decision="allow",
                     status="ok", via="api")
        return new

    @app.get("/metrics")
    async def prom():
        return Response(generate_latest(metrics.REGISTRY), media_type=CONTENT_TYPE_LATEST)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    return create_app()
