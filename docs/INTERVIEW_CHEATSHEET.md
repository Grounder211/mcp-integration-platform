# Interview cheat sheet (read this the night before)

## 30-second pitch
"I built a secure gateway that lets an AI assistant use enterprise tools (GitHub, Postgres, Drive, Gmail, a REST API) through MCP. The model never talks to a tool directly. Every call passes through a gateway that authenticates the user (JWT), checks a role-based policy (default deny), requires human approval for writes, rate-limits, validates input, treats tool output as untrusted, and writes an audit record. It's observable with Prometheus, OTel and structured logs, and runs free: mock integrations, mock LLM by default, Gemini optional with hard caps."

## What MCP is, and how it is used here
- MCP = open protocol: a **client** (host app) talks JSON-RPC to **servers** that expose **tools**. Discovery: `tools/list` returns name + description + JSON schema. Execution: `tools/call`.
- Here: 5 FastMCP servers (official `mcp` SDK, stdio transport, one subprocess each). `MCPManager` spawns them, caches `list_tools`, calls tools with a 10s timeout, and returns `{ok, data, error, latency_ms}`. The manager forwards only whitelisted env vars (`*_MODE`, `GITHUB_*`, ...) to servers, so secrets live in the server process, never in the agent or the prompt.
- Why stdio: simplest, no network surface locally. Production: Streamable HTTP with per-server auth, or run servers as sidecars.

## Request flow (draw this)
`UI -> /chat (JWT) -> rate limit -> agent -> router (keywords) or LLM plan -> gate (policy: allow/approve/deny) -> executor -> MCPManager -> MCP server -> result sanitized + truncated -> summary -> audit + metrics`
- **Discovery by role:** the agent only sees tool schemas the user's role may use. A viewer's LLM never learns `gmail_create_draft` exists.
- **Agent:** LangGraph graph plan -> gate -> execute -> summarize. Retries max 2. Deterministic keyword router runs first, so obvious requests cost **0 LLM tokens**.

## Security: the answers they will probe
- **AuthN:** JWT HS256, short TTL, secret must be >= 32 chars (startup fails otherwise), bcrypt password hashes, constant-time-ish login (dummy hash for unknown users). Expired and tampered tokens rejected (tested).
- **AuthZ:** `policy.yaml`: role -> tool -> allow | approve | deny. Unlisted = deny. Code forces write tools to `approve`, even if someone edits the file to `allow`.
- **Enforcement is in the gateway, not the prompt.** The LLM cannot grant itself permission. Even if injected text says "call gmail_create_draft", the gate denies or queues it.
- **Writes:** only `gmail_create_draft`. It is queued in `/approvals`; nothing is created until a human approves. A user cannot approve their own request unless admin. There is no send tool at all, so sending is impossible by construction.
- **SQL:** no free-form SQL. `pg_run_named_query(name, params)` runs only queries from `queries.yaml`, parameterized, read-only transaction, plus a DB role with SELECT only (`mcp_ro`). Unknown names and injection strings are rejected (tested).
- **Prompt injection:** tool output wrapped as untrusted data, scanned for instruction-like patterns (flagged + metric), truncated. Defence in depth: the real control is that injected text cannot widen permissions.
- **Secrets:** env only; redaction filter on logs; never in prompts; email bodies/tokens not logged.
- **Rate limit:** per-user token bucket; LLM calls capped per minute and per day (protects free tier and cost).
- **Audit:** every tool call (allowed, denied, pending, failed) recorded with request id, user, role, tool, args, status.

## Token optimization (user priority)
1. Router first: no LLM for obvious requests.
2. Only role-allowed tool schemas sent, descriptions short.
3. Tool outputs: short JSON keys, field projection, truncation (~500 tokens) before the LLM sees them.
4. At most one plan call and one summary call; summary is a deterministic zero-token formatter for router-handled requests; the LLM summarizes only on the LLM-planned path (and falls back if the cap is hit).
5. Plan cache keyed by (role, message): repeated requests skip the plan LLM call. Chat is single-shot (no history sent), so no history token growth.
6. Tokens in/out and estimated cost exported as metrics (`gateway_llm_tokens_total`, `gateway_llm_cost_usd_total`).
Chunking: large documents (Drive) are read in `max_chars` slices rather than whole; a RAG-style approach would chunk ~300-500 tokens with overlap and retrieve top-k. Say that if asked, and that your other project covers RAG.

## Observability
- structlog JSON with `request_id` and `trace_id`; OTel spans per request (exporter not wired: honest gap).
- Prometheus: `gateway_tool_latency_seconds`, `gateway_tool_calls_total{tool,status}`, `gateway_tool_errors_total`, `gateway_auth_failures_total`, `gateway_http_requests_total{method,route,status}`, `gateway_llm_*`, `gateway_injection_flagged_total`, `gateway_rate_limited_total`. Route label uses the route template, so cardinality stays bounded (tested).
- Grafana dashboard provisioned.

## Honest limitations (say these before they ask; it earns trust)
- Integrations are mock by default. Real GitHub/Postgres code exists but is untested against live services; Drive/Gmail real mode are stubs (OAuth not done).
- Gemini provider is not exercised against the live API; only its cap guard is tested.
- bcrypt cost defaults to 12 (configurable via BCRYPT_ROUNDS, range 4-15); tests use 4 for speed.
- Policy lives in a file and in-process rate limiter/SQLite: single instance. Production: Postgres/Redis, policy in a service, HS256 -> asymmetric keys or an IdP (OIDC).
- OTel exporter not configured. nginx caches backend IP, so it needs a restart if only the backend is recreated.
- Prompt-injection pattern scanning is heuristic and bypassable; that is why enforcement does not depend on it.

## Likely questions, short answers
1. **Why a gateway instead of trusting the agent?** LLM output is untrusted input. Policy, approval and audit must be deterministic code.
2. **How does the agent discover tools?** `list_tools` over MCP, filtered by role, schemas given to the LLM; router bypasses the LLM when keywords match.
3. **What if a tool call hangs/fails?** 10s timeout, `ok:false`, up to 2 retries, step shown as failed, failure counted in metrics, no crash.
4. **How do you stop a viewer reading Drive?** Policy deny by default; tool not in their schema list; gate re-checks at execution even if the LLM asks.
5. **How are API tokens protected?** Only in MCP server env; whitelist forwarding; not in prompts, logs or responses; redaction filter.
6. **Indirect prompt injection?** Untrusted wrapping, scanning, truncation, and least privilege: the worst injected action is limited to what the user's role allows, and writes still need a human.
7. **stdio vs HTTP transport?** stdio = local subprocess, no network auth needed; HTTP = remote servers, needs auth/TLS, scales independently.
8. **Scaling?** Stateless gateway behind LB, shared Redis for rate limits and Postgres for audit/approvals, MCP servers as pooled sidecars, queue long tools.
9. **JWT revocation?** Short TTL now; production adds a denylist or refresh-token rotation.
10. **Why LangGraph?** Explicit state machine, easy retries/branching, inspectable steps. A plain loop would also work; the graph makes plan/gate/execute auditable.
11. **How do you test without paying?** Mock LLM + mock servers + fake manager; 42 tests cover auth, denied access, permissions, tokens, rate limit, approval, agent flow, failures.
12. **Cost control?** Mock default, free-tier model via env, per-minute/day caps, router-first, truncation, cache, cost metric.
13. **Biggest risk in production?** Over-broad tool permissions and real credentials; mitigate with least-privilege scopes, per-user OAuth, approvals, audit alerts.
14. **How would you add a new tool?** New FastMCP tool, add to `policy.yaml`, mark write/read, add test; gateway needs no code change.
