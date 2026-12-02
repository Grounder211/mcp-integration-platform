# MCP Integration Platform: Engineering Decision Report

Audience: interview preparation. Focus: decisions, trade-offs, failures found, and how each was fixed. Everything marked "verified" was run; everything marked "not verified" was not.

## 1. Verification status (be precise about this in the interview)

| Area | Status |
|---|---|
| Gateway auth, RBAC, approvals, rate limit, audit, agent, retries | Verified: 44 automated tests pass |
| 5 MCP servers over stdio, tool discovery (11 tools) | Verified in tests and through the live gateway (mock mode) |
| GitHub real mode (read-only fine-grained token) | Verified live: real repo list, 404 handling, no token in logs or audit DB |
| Docker Compose stack (backend, nginx frontend, Postgres, Prometheus, Grafana) | Verified: healthy, login and chat through nginx, Prometheus target up, Grafana dashboard provisioned |
| Postgres real mode, Drive/Gmail real mode, live Gemini calls, OTel exporter | Not verified. Postgres code exists, Drive/Gmail real mode are stubs (OAuth not built), Gemini only has the cap guard tested |

## 2. Architecture and the reasoning behind it

**Core decision: the LLM is an untrusted component; the gateway is the trust boundary.** Everything that must be deterministic (identity, permission, approval, audit, rate limits) is plain code the model cannot influence. The model only proposes; the gateway disposes.

Flow: `UI -> /chat (JWT) -> rate limit -> agent (router, else LLM plan) -> gate (policy) -> executor -> MCPManager -> MCP server -> sanitize/truncate -> audit + metrics -> reply`.

Decisions:
1. **One chokepoint (`executor.execute`).** Validation, policy, audit, call, retry, sanitize all live in one function, so no code path can reach a tool without being checked and logged. Alternative (checks scattered in each endpoint) is how bypasses happen.
2. **MCP servers as separate processes (stdio).** Isolation: a crash or hang in the GitHub server cannot take down the gateway; secrets exist only in the server's environment. Trade-off: process-per-server memory and slower cold start (about 30 seconds for 5 servers in Docker). Production alternative: Streamable HTTP with per-server auth.
3. **Contract-first parallel build.** I wrote `docs/CONTRACT.md` (tool names, manager interface, REST routes, file ownership) before three workers built backend, MCP servers, and frontend/infra in parallel. Result: pieces integrated with few conflicts. Cost: contract gaps surfaced at integration (see failures).
4. **Mock-by-default, per-service switch (`<SERVICE>_MODE`).** Lets the whole system be developed and tested at $0 and without credentials, and lets us flip one service to real at a time. Risk: mocks can hide real-world bugs, which the GitHub test confirmed (section 5).

## 3. Security decisions, with the reason for each

| Control | Decision | Why this and not the alternative |
|---|---|---|
| AuthN | JWT HS256, 30-minute TTL, secret must be at least 32 chars or startup fails, bcrypt hashes, dummy hash for unknown users | Fail-fast on weak secrets beats silently running insecure. Dummy hash equalizes timing so usernames cannot be enumerated. HS256 is fine for one service; multi-service needs RS256/OIDC |
| bcrypt cost | Configurable, default 12, tests use 4 | Initially hard-coded to 4 for test speed, which I flagged as a production weakness and fixed |
| AuthZ | `policy.yaml`: role -> tool -> allow/approve/deny, default deny | Allow-list means a new tool is unusable until someone grants it deliberately |
| Write safety | Write tools are forced to `approve` in code even if the file says `allow` | Config can be wrong or tampered with; the invariant is enforced in code |
| Approvals | Human click required; requester cannot approve their own request unless admin | Prevents one compromised account from self-authorizing |
| Gmail | Only `create_draft` exists. No send tool at all | Strongest control is the capability not existing, not a rule forbidding it |
| SQL | No free-form SQL. Named parameterized queries from `queries.yaml`, read-only transaction, plus a SELECT-only DB role (`mcp_ro`) | Three layers; any one failing does not expose the DB. Free-form SQL from an LLM is injection by design |
| Tool discovery | Agent only receives schemas for tools its role may use | Reduces attack surface and also saves tokens |
| Prompt injection | Tool output wrapped as untrusted data, pattern-scanned, truncated, flagged in metrics | Scanning is heuristic and bypassable, so it is only a signal. The real defence is least privilege: injected text cannot widen permissions, and writes need a human |
| Secrets | Env only; the manager forwards a whitelist of env vars to servers; log redaction; never in prompts | Whitelist (not blacklist) means a new secret is not leaked by default |
| Audit | Every call (allowed, denied, pending, failed) recorded; SQLite triggers make the table append-only (UPDATE and DELETE abort) | Tamper resistance at the storage layer, not just app convention. Not yet hash-chained |
| Rate limiting | Per-user token bucket; separate LLM per-minute and per-day caps | Protects both availability and the free-tier budget |
| Containers | Backend runs as non-root user | Limits blast radius if the process is compromised |

## 4. Token and cost optimization (decision log)
1. **Deterministic router first.** Obvious requests ("list my github repos") never call an LLM: 0 tokens, lower latency, no hallucinated tool names. LLM is the fallback for ambiguity.
2. **Only role-allowed schemas go in the prompt.** Fewer tokens and a smaller attack surface.
3. **Results shaped before the model sees them:** short JSON keys, field projection, truncation (tool result max chars, server cap 1500).
4. **Max two LLM calls per request** (plan, summarize). Router-handled requests use a deterministic zero-token formatter.
5. **Plan cache** keyed by (role, message). Chat is single-shot, so no history growth.
6. **Hard caps** per minute and per day, plus token and estimated-cost metrics. Free tier only; mock provider is the default.
Trade-off to state: the router is keyword-based, so it is brittle to phrasing; the LLM fallback covers that but costs tokens.

## 5. Failures and errors encountered (what broke, why, how fixed)

| # | Failure | Root cause | Fix | Lesson |
|---|---|---|---|---|
| 1 | Servers would not start on newest `mcp` | `mcp` 2.x removed `FastMCP` | Pinned `mcp<2` | Pin fast-moving SDKs; Python 3.14 was also too new, used 3.12 via uv |
| 2 | Tool count mismatch (I briefed workers "9 tools") | My miscount; contract had 11 | Tests assert the 11 exact names | Tests should encode the contract |
| 3 | Backend container crashed at start | Dockerfile ran `app.main:app`; real entry is a factory (`app_factory --factory`) | Fixed CMD | Compose "builds" does not mean "runs"; run it |
| 4 | Backend would refuse to boot in Docker | Compose default JWT secret under 32 chars (my own fail-fast rule rejected it) | Longer demo default | The guard worked as designed |
| 5 | Config ignored in Docker | Wrong policy/DB paths; `LLM_MODE` vs `LLM_PROVIDER`; `PG_READONLY_DSN` vs `POSTGRES_DSN` (the env whitelist silently dropped it) | Reconciled names and paths | Three workers guessed env names; shared `.env.example` should be the single source |
| 6 | Grafana panels empty | Dashboard queried `tool_calls_total` but exported name is `gateway_tool_calls_total`; `http_requests_total` did not exist | Prefixed names; added `gateway_http_requests_total{method,route,status}` | Verify dashboards against live `/metrics`, not assumptions |
| 7 | 502 for about 30 seconds after start | nginx up before backend finished spawning MCP servers | Backend healthcheck; frontend waits on `service_healthy` | Readiness is not liveness |
| 8 | 502 after recreating only the backend | nginx resolved the backend IP once at startup | Restart frontend (known gap; fix is a resolver with a variable upstream) | Static DNS caching in proxies |
| 9 | Port collision | Other project already on port 8000 | Moved this stack to 8010/5180 and never touched the other project | Two projects on one machine need distinct ports and compose project names |
| 10 | GitHub token appeared "unset" | Duplicate empty `GITHUB_TOKEN=` line later in `.env` overrode the real one when sourced | Removed duplicate | Last assignment wins when sourcing env files |
| 11 | Local script crashed | Relative `policy.yaml` path broke after `cd backend` | Absolute paths | |
| 12 | **Found only by the real GitHub test:** 404 retried 3 times and returned a raw URL error | Retry logic treated all failures as transient | 401/403/404/422 are marked permanent and not retried; error message is concise. Regression test added | Mocks cannot reveal real failure semantics. Retry only transient errors (timeouts, 429, 5xx) |
| 13 | Metric label cardinality risk | Using the raw URL path as a label lets scanners create unlimited series | Label by route template; unknown paths become `unmatched`; test asserts it | Cardinality is a production incident waiting to happen |

## 6. Infrastructure level
- **Compose services:** backend (FastAPI + MCP subprocesses), frontend (nginx serving the React build and proxying `/api/` to the backend), Postgres 16 (init SQL creates sample data and a SELECT-only `mcp_ro` role), Prometheus (scrapes `/metrics`), Grafana (provisioned datasource and dashboard JSON).
- **Backend image:** python 3.12-slim, `uv` for locked dependency installs, runs as non-root, healthcheck hits `/healthz`.
- **Observability:** structlog JSON with `request_id` and `trace_id`; Prometheus metrics: tool latency histogram, calls by status, errors, auth failures, injection flags, rate-limit hits, LLM tokens and cost, HTTP requests by route. OTel spans per request and per tool call, no exporter wired.
- **State:** SQLite for users, approvals, audit. Fine for one instance; this is the first thing to replace.
- **AWS/Azure path (documented, not deployed):** `docs/aws-azure.md`.

## 7. Production gaps and how I would close them
1. Single instance, SQLite, in-process rate limiter: move to Postgres for audit/approvals and Redis for rate limits; run the gateway stateless behind a load balancer.
2. HS256 and no revocation: short TTL now; add refresh-token rotation and a denylist, or delegate to an IdP (OIDC).
3. Policy in a file: move to a versioned store with change audit; require approval for policy changes.
4. Per-user OAuth for Gmail/Drive instead of one shared credential, so access matches the human's own permissions.
5. Audit hash chain and export to immutable storage.
6. Alert rules (Prometheus): auth-failure spike, denied-call spike, injection flags, tool error rate, LLM cost.
7. OTel exporter to a collector; tracing across the MCP boundary.
8. Circuit breaker around each MCP server so a failing integration stops being called.
9. nginx resolver fix; a real GitHub/Postgres integration test suite in CI against sandbox accounts.

## 8. Likely technical questions: decision-focused answers

1. **Why a gateway rather than letting the agent call MCP servers directly?** Policy, approval and audit need to be deterministic and unbypassable. LLM output is untrusted input, so the enforcement point cannot be the model.
2. **Why stdio MCP transport?** No network surface, simplest isolation locally. For remote/shared servers I would use Streamable HTTP with mutual auth, accepting added latency and ops burden.
3. **Why default-deny with an allow-list?** Failures should be safe. A forgotten tool is unusable, not exposed.
4. **Why force writes to `approve` in code?** Config drift or tampering must not be able to create an unattended write path.
5. **A tool result contains "ignore previous instructions". What happens?** It is wrapped as data, scanned and flagged, truncated; more importantly the model cannot expand its permissions, and any write still needs a human approval.
6. **How do you avoid SQL injection with an LLM in the loop?** The model never writes SQL. It picks a named query and supplies parameters validated against a schema; the query runs parameterized in a read-only transaction under a SELECT-only role.
7. **How do you handle tool failures?** Timeout per call, structured `ok:false` result, up to 2 retries for transient failures only, permanent client errors fail immediately, failure counted in metrics and audit. (I learned the permanent-error distinction from a real failure.)
8. **How do you keep tokens low?** Route deterministically first, send only allowed schemas, shrink results, cap calls, cache plans, meter cost.
9. **How would you scale this?** Stateless gateway replicas, shared Redis and Postgres, pooled MCP sidecars, queue slow tools, per-tenant rate limits.
10. **How do you protect API tokens?** They exist only in the MCP server process environment via a whitelist; never in prompts, responses, logs or audit args (redaction); verified by grepping logs and the audit database for the real token after a live run.
11. **How is the audit log trustworthy?** Append-only enforced by database triggers, every decision recorded including denials; next step is hash chaining and external immutable storage.
12. **What would you do about JWT revocation?** Short TTL now; production: refresh rotation plus denylist or an IdP.
13. **What is the biggest remaining risk?** Real credentials with broad scopes. Mitigation: least-privilege tokens (used read-only, repo-scoped, 7-day token for the live test), per-user OAuth, approvals, alerting.
14. **What did testing with real GitHub teach you?** Mocks passed while real behavior exposed wasteful retries and noisy errors; I fixed and added a regression test. It is why mock-only validation is not enough.
15. **How did you coordinate parallel work?** Contract-first: shared interface doc and disjoint file ownership; integration surfaced env-name and metric-name mismatches, which I found by running the stack, not by reading reports.
16. **What would you NOT claim?** That Drive/Gmail/Postgres real modes or live Gemini work: they are not verified.
17. **How do you test without paying?** Mock LLM, mock servers, a fake manager injected via dependency, plus one deliberate live test on a free read-only token.
18. **Why LangGraph?** Explicit state machine (plan, gate, execute, summarize) makes steps inspectable and retries/branches explicit. A plain loop would work; the graph also reads well in an architecture discussion.
19. **Cardinality?** Route templates as metric labels, never raw paths or user ids.
20. **Why did you separate the two projects?** They have no relationship: separate repos, venvs, ports, databases and compose projects; this one never reads or imports the other.

## 9. Demo script (3 minutes)
1. Log in as viewer: Tools tab shows 5 of 11 tools.
2. "search drive for budget": denied, zero tokens.
3. "list my github repos" (real mode): real data, latency shown.
4. Log in as analyst: "draft an email to bob@x.com subject hi body hello": queued for approval; try to approve own request: 403.
5. Admin: History tab (audit) and Grafana dashboard.
