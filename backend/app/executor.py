"""Single choke point for tool calls: validate -> policy -> audit -> call (retry) -> sanitize."""
import asyncio
import time
from dataclasses import dataclass, field
from pydantic import ValidationError

from . import metrics
from .logging_setup import get_logger
from .sanitize import wrap_untrusted
from .security import User
from .telemetry import current_trace_id, tracer
from .tool_schemas import TOOL_MODELS, validate_args

log = get_logger()


@dataclass
class Gate:
    action: str  # allow | approve | deny | invalid
    args: dict = field(default_factory=dict)
    reason: str = ""


@dataclass
class ToolOutcome:
    ok: bool
    data: object = None
    error: str | None = None
    latency_ms: float = 0.0
    attempts: int = 1
    safe_text: str = ""
    flagged: bool = False


class ToolExecutor:
    def __init__(self, settings, manager, policy, audit):
        self.s, self.manager, self.policy, self.audit = settings, manager, policy, audit

    def gate(self, user: User, tool: str, args: dict, request_id: str, via: str = "agent") -> Gate:
        def rec(decision, reason, status):
            self.audit.record(request_id=request_id, trace_id=current_trace_id(), user=user.username,
                              role=user.role, tool=tool, args=args, decision=decision, status=status,
                              error=reason, via=via)
            metrics.TOOL_CALLS.labels(tool=tool[:64], status=status).inc()

        if tool not in TOOL_MODELS:
            rec("deny", "unknown tool", "denied")
            return Gate("deny", reason="unknown tool")
        action = self.policy.action(user.role, tool)
        if action == "deny":
            rec("deny", "policy", "denied")
            return Gate("deny", reason="denied by policy")
        try:
            clean = validate_args(tool, args)
        except ValidationError as e:
            rec(action, "invalid input", "invalid")
            return Gate("invalid", reason="; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))
        if action == "approve":
            return Gate("approve", clean)  # audited by caller once approval id exists
        return Gate("allow", clean)

    async def execute(self, user: User, tool: str, args: dict, request_id: str, *,
                      decision: str = "allow", via: str = "agent") -> ToolOutcome:
        attempts, out = 0, None
        with tracer().start_as_current_span("tool.call") as span:
            span.set_attribute("tool.name", tool)
            span.set_attribute("user.role", user.role)
            t0 = time.perf_counter()
            for attempt in range(self.s.tool_max_retries + 1):
                attempts += 1
                try:
                    r = await self.manager.call_tool(tool, args)
                    out = (bool(r.get("ok")), r.get("data"), r.get("error"))
                except Exception as e:  # manager crash == tool failure
                    out = (False, None, f"{type(e).__name__}")
                if out[0] or "permanent:" in str(out[2] or ""):  # client errors: do not retry
                    break
                if attempt < self.s.tool_max_retries:
                    await asyncio.sleep(self.s.retry_backoff_s * (attempt + 1))
            latency = (time.perf_counter() - t0) * 1000
            ok, data, err = out
            span.set_attribute("tool.ok", ok)
        metrics.TOOL_LATENCY.labels(tool=tool).observe(latency / 1000)
        metrics.TOOL_CALLS.labels(tool=tool, status="ok" if ok else "error").inc()
        if not ok:
            metrics.TOOL_ERRORS.labels(tool=tool).inc()
        safe, flagged = ("", False)
        if ok:
            safe, flagged = wrap_untrusted(tool, data, self.s.tool_result_max_chars)
            if flagged:
                metrics.INJECTION.inc()
        self.audit.record(request_id=request_id, trace_id=current_trace_id(), user=user.username,
                          role=user.role, tool=tool, args=args, decision=decision,
                          status="ok" if ok else "error", latency_ms=latency,
                          error=None if ok else str(err)[:200], flagged=flagged, via=via)
        log.info("tool_call", tool=tool, ok=ok, latency_ms=round(latency, 1), attempts=attempts, flagged=flagged)
        return ToolOutcome(ok, data, None if ok else str(err)[:200], latency, attempts, safe, flagged)
