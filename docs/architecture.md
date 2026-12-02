# Architecture

```mermaid
flowchart LR
  U[Browser: React dashboard] -->|JWT, REST| GW
  subgraph GW[Gateway - FastAPI]
    AUTH[AuthN: JWT + roles] --> POL[Policy engine: policy.yaml]
    POL --> AGENT[LangGraph agent]
    POL --> APPR[Approval queue]
    AGENT --> MGR[MCPManager]
    AUD[(Audit log)]
    MET[/metrics/]
  end
  MGR -- stdio --> S1[github MCP]
  MGR -- stdio --> S2[postgres MCP - named queries]
  MGR -- stdio --> S3[gdrive MCP]
  MGR -- stdio --> S4[gmail MCP - draft only]
  MGR -- stdio --> S5[rest_api MCP]
  S2 --> PG[(Postgres read-only role)]
  AGENT --> LLM[LLM: mock default]
  MET --> PROM[Prometheus] --> GRAF[Grafana]
  GW --> AUD
```

## Request flow
1. `POST /auth/login` returns a short-lived JWT carrying the role.
2. `POST /chat`: the agent discovers tools via `MCPManager.list_tools()` (filtered by role), plans, and for each tool call the gateway asks the policy engine: `allow` runs, `approve` creates an approval request, `deny` (default) is refused.
3. Every decision and execution is written to the audit log and counted in Prometheus.
4. Admins/analysts resolve approvals via `/approvals/{id}/decide`; the dashboard renders it all.

## Boundaries
- MCP servers never see JWTs, policies or other users' data; they get tool args only.
- Gateway never exposes free SQL or a Gmail send tool; those capabilities do not exist.
