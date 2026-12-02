"""LangGraph agent: plan -> gate -> execute -> summarize."""
import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import metrics
from .executor import ToolExecutor
from .llm import LLMCapExceeded, Provider, ResponseCache
from .router import route
from .security import User


class AgentState(TypedDict, total=False):
    user: User
    message: str
    request_id: str
    calls: list[dict]
    source: str            # router | llm | none
    runnable: list[dict]   # gate-approved, auto-allowed
    steps: list[dict]
    pending: list[str]
    results: list[str]     # sanitized, wrapped tool outputs
    raw: list[tuple]
    tokens: dict
    reply: str


class Agent:
    def __init__(self, settings, manager, policy, executor: ToolExecutor, approvals, provider: Provider):
        self.s, self.manager, self.policy, self.ex = settings, manager, policy, executor
        self.approvals, self.provider, self.cache = approvals, provider, ResponseCache()
        self.graph = self._build()

    # --- cost accounting -------------------------------------------------
    def _count(self, st: AgentState, r) -> dict:
        t = dict(st["tokens"])
        t["in"] += r.tokens_in
        t["out"] += r.tokens_out
        cost = (r.tokens_in * self.s.llm_price_in_per_1m + r.tokens_out * self.s.llm_price_out_per_1m) / 1e6
        if self.provider.name == "mock":
            cost = 0.0
        t["cost_usd"] = round(t["cost_usd"] + cost, 8)
        metrics.LLM_TOKENS.labels(direction="in").inc(r.tokens_in)
        metrics.LLM_TOKENS.labels(direction="out").inc(r.tokens_out)
        metrics.LLM_COST.inc(cost)
        return t

    async def _tool_schemas(self, role: str) -> list[dict]:
        allowed = self.policy.allowed_tools(role)  # LLM only sees role-allowed tools
        try:
            tools = await self.manager.list_tools()
        except Exception:
            tools = []
        return [t for t in tools if t["name"] in allowed]

    # --- nodes -----------------------------------------------------------
    async def plan(self, st: AgentState) -> AgentState:
        calls = route(st["message"])
        if calls is not None:
            return {"calls": calls, "source": "router"}
        schemas = await self._tool_schemas(st["user"].role)
        key = self.cache.key("plan", st["user"].role, st["message"])
        r, tok = self.cache.get(key), st["tokens"]
        if r is None:
            try:
                r = await self.provider.plan(st["message"], schemas)
            except LLMCapExceeded:
                return {"calls": [], "source": "none", "reply": "LLM usage cap reached; try a more specific request."}
            self.cache.put(key, r)
            tok = self._count(st, r)
        return {"calls": r.calls[:3], "source": "llm" if r.calls else "none", "tokens": tok}

    async def gate(self, st: AgentState) -> AgentState:
        user, steps, pending, runnable = st["user"], [], [], []
        for c in st.get("calls", []):
            tool, args = str(c.get("tool", "")), c.get("args") or {}
            g = self.ex.gate(user, tool, args if isinstance(args, dict) else {}, st["request_id"])
            if g.action in ("deny", "invalid"):
                steps.append({"tool": tool, "args": {}, "status": "denied" if g.action == "deny" else "invalid",
                              "latency_ms": 0.0, "detail": g.reason})
            elif g.action == "approve":
                aid = self.approvals.create(user.username, user.role, tool, g.args)
                pending.append(aid)
                self.ex.audit.record(request_id=st["request_id"], user=user.username, role=user.role, tool=tool,
                                     args=g.args, decision="approve", status="pending_approval",
                                     error=f"approval_id={aid}")
                steps.append({"tool": tool, "args": {k: v for k, v in g.args.items() if k != "body"},
                              "status": "pending_approval", "latency_ms": 0.0, "approval_id": aid})
            else:
                runnable.append({"tool": tool, "args": g.args})
        return {"steps": steps, "pending": pending, "runnable": runnable}

    async def execute(self, st: AgentState) -> AgentState:
        steps, results, raw = list(st["steps"]), [], []
        for c in st["runnable"]:
            o = await self.ex.execute(st["user"], c["tool"], c["args"], st["request_id"])
            steps.append({"tool": c["tool"], "args": c["args"], "status": "ok" if o.ok else "error",
                          "latency_ms": round(o.latency_ms, 1), "attempts": o.attempts,
                          **({"flagged": True} if o.flagged else {}), **({"detail": o.error} if not o.ok else {})})
            if o.ok:
                results.append(o.safe_text)
                raw.append((c["tool"], o.data))
            else:
                results.append(f'<untrusted_tool_output tool="{c["tool"]}">error: {o.error}</untrusted_tool_output>')
        return {"steps": steps, "results": results, "raw": raw}

    async def summarize(self, st: AgentState) -> AgentState:
        if st.get("reply"):
            return {}
        steps, parts, tok = st["steps"], [], st["tokens"]
        if st.get("source") == "llm" and st.get("results"):
            key = self.cache.key("sum", st["user"].role, st["message"], st["results"])
            r = self.cache.get(key)
            if r is None:
                try:
                    r = await self.provider.summarize(st["message"], st["results"])
                    self.cache.put(key, r)
                    tok = self._count(st, r)
                except LLMCapExceeded:
                    r = None
            if r:
                parts.append(r.text)
        else:  # deterministic, zero-token summary
            for tool, data in st.get("raw", []):
                s = json.dumps(data, separators=(",", ":"), default=str)
                parts.append(f"{tool}: {s[:300]}{'...' if len(s) > 300 else ''}")
        for s in steps:
            if s["status"] == "denied":
                parts.append(f"{s['tool'] or 'request'}: not permitted for your role.")
            elif s["status"] == "invalid":
                parts.append(f"{s['tool']}: invalid input ({s.get('detail')}).")
            elif s["status"] == "error":
                parts.append(f"{s['tool']}: failed after {s.get('attempts', 1)} attempt(s).")
            elif s["status"] == "pending_approval":
                parts.append(f"{s['tool']}: queued for human approval (id {s['approval_id']}); nothing was created yet.")
        if not parts:
            parts.append("I couldn't map that to an available tool. Try e.g. 'list repos' or 'show customers'.")
        return {"reply": "\n".join(parts), "tokens": tok}

    def _build(self):
        g = StateGraph(AgentState)
        for n in ("plan", "gate", "execute", "summarize"):
            g.add_node(n, getattr(self, n))
        g.add_edge(START, "plan")
        g.add_edge("plan", "gate")
        g.add_edge("gate", "execute")
        g.add_edge("execute", "summarize")
        g.add_edge("summarize", END)
        return g.compile()

    async def run(self, user: User, message: str, request_id: str) -> dict:
        init: AgentState = {"user": user, "message": message, "request_id": request_id, "steps": [],
                            "pending": [], "results": [], "raw": [], "runnable": [],
                            "tokens": {"in": 0, "out": 0, "cost_usd": 0.0}}
        out = await self.graph.ainvoke(init)
        return {"reply": out["reply"], "steps": [{k: v for k, v in s.items() if k in
                ("tool", "args", "status", "latency_ms", "detail", "approval_id", "attempts", "flagged")}
                for s in out["steps"]],
                "pending_approval_ids": out["pending"], "tokens": out["tokens"]}
