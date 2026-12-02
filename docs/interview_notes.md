# Interview notes

## Phases: what was built
1. **MCP servers** (FastMCP, stdio): 5 servers, 10 tools, deterministic mock data.
2. **MCP client manager**: spawns servers, `list_tools`, `call_tool` returning `{ok,data,error,latency_ms}`; no policy.
3. **Gateway**: FastAPI, JWT auth, RBAC policy, approvals, audit, metrics.
4. **Agent**: LangGraph loop (mock LLM default) discovering tools dynamically.
5. **Dashboard + deploy**: React/Vite UI, docker-compose with Postgres, Prometheus, Grafana.

## MCP communication
Gateway acts as MCP client; each server is a child process speaking JSON-RPC over stdio (initialize, tools/list, tools/call). Stdio means no network exposure and no server-side auth surface; the gateway is the single trust boundary.

## Agent tool discovery
Agent calls `tools/list` at runtime, filters by the caller's role (policy), and passes only allowed tool schemas to the LLM. Adding a server needs no agent code change. Fewer tools in context also saves tokens.

## AuthN / AuthZ
AuthN: JWT (HS256, short expiry, role claim). AuthZ: policy.yaml role -> tool -> allow/approve/deny, default deny. Checked at call time in the gateway, so prompt injection cannot widen privileges.

## Token protection
JWT in memory/sessionStorage, never localStorage; never logged; secrets via env/secret manager; tool outputs scrubbed; MCP servers never receive the user JWT.

## Policy enforcement
Single choke point before `call_tool`. `approve` persists a pending request; the agent returns `pending_approval_ids`; a human decides; only then it executes. Admin edits via `PUT /policy`.

## Observability
Metrics: `tool_latency_seconds`, `tool_calls_total{status}`, `auth_failures_total`, `http_requests_total{status}`, `llm_tokens_total{direction}`, `llm_cost_usd_total`. `X-Request-ID` correlates logs, audit rows and errors. Grafana dashboard provisioned.

## Trade-offs
- stdio child processes: simple and isolated, but scale with the gateway, not independently.
- Mock-first: free and deterministic, but real-API edge cases are untested.
- File-based policy: auditable in git, but hot reload/consistency across replicas needs a store.
- HS256 shared secret: simple; production prefers asymmetric keys/OIDC.

## Production failure scenarios
- MCP server crashes: manager should restart, calls return `ok:false`; alert on error rate.
- Slow tool: timeouts + p95 latency alert; circuit-break.
- Policy file corrupt: fail closed (default deny).
- Approval backlog / stale approvals: expiry and notify.
- LLM cost runaway: per-user token budgets, `llm_cost_usd_total` alert.
- Brute-force login: `auth_failures_total` alert, rate limiting.
- DB outage: Postgres tools fail gracefully; others unaffected.

## Likely Q&A
1. **Why MCP instead of direct API calls?** Uniform discovery and schema, decoupled tool providers.
2. **Why stdio?** Local isolation, no ports; HTTP/SSE for remote servers later.
3. **Where is authorization enforced?** Gateway, before every call, never in the prompt.
4. **Prompt injection from tool output?** Policy limits blast radius; writes need approval; no send tool; output is data.
5. **Why no free SQL?** Named parameterized queries plus a SELECT-only role: two independent controls.
6. **Why default deny?** New tools are unusable until explicitly granted.
7. **How are approvals safe?** Stored server-side with args; decider checked by role; args immutable after request.
8. **JWT storage risks?** XSS can read sessionStorage; mitigate with CSP, short expiry; httpOnly cookies are an alternative with CSRF handling.
9. **How do you revoke a token?** Short expiry plus a denylist or key rotation.
10. **How is cost controlled?** Mock LLM by default; token metrics; budgets; trimmed schemas.
11. **How do you test without real services?** Mock mode flags; deterministic data; tests assert policy decisions.
12. **Scaling?** Stateless gateway replicas; move approvals/audit/policy to Postgres; MCP servers per replica or remote.
13. **What if two roles conflict?** Per-role tables; explicit deny wins, default deny.
14. **Why Prometheus metrics at gateway?** Single place sees every call, outcome and latency.
15. **How do you audit?** Append-only rows: user, tool, args hash, decision, status, latency, request id.
16. **What would you add next?** OIDC, rate limits, per-tool timeouts, streaming chat, asymmetric JWT.
17. **Why LangGraph?** Explicit state machine, resumable around approvals.

## Token optimization
- Role-filtered tool list: fewer schemas in the prompt.
- Short tool descriptions and compact JSON (short keys, truncated results, `limit` defaults of 5).
- `drive_read` `max_chars` cap; summarize before feeding back.
- Cap agent steps; stop on pending approval rather than looping.
- Mock LLM for dev/CI; real model only when enabled; track `llm_tokens_total` and cost.
- Prompt caching of the static system prompt + tool schemas when a real model is used.
