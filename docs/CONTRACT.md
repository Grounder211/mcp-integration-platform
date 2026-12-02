# Shared contract (all workers obey; do not edit other workers' files)

Defaults approved: all integrations MOCK by default (env `*_MODE=mock|real`), Python 3.12 via uv, LangGraph agent, LLM default = mock. Free/OSS only. No real credentials, no network calls to paid services.

## Ownership (disjoint files)
- Worker A: `backend/` (except `app/mcp_client/`), `pyproject.toml`, `.env.example`
- Worker B: `mcp_servers/`, `backend/app/mcp_client/`, `backend/tests/test_mcp_*.py`
- Worker C: `frontend/`, `deploy/`, `Dockerfile*`s, `docs/` (except CONTRACT.md), `README.md`

## MCP tools (FastMCP stdio servers, names exact)
- github: `github_list_repos()`, `github_list_issues(repo:str, state:str="open")`, `github_list_prs(repo:str, state:str="open")`  [read]
- postgres: `pg_run_named_query(name:str, params:dict={})`, `pg_list_queries()` [read; named parameterized queries only, never free SQL]
- gdrive: `drive_search(query:str, limit:int=5)`, `drive_read(file_id:str, max_chars:int=2000)` [read]
- gmail: `gmail_search(query:str, limit:int=5)` [read], `gmail_create_draft(to:str, subject:str, body:str)` [WRITE, no send tool exists]
- rest_api: `api_get_customers(limit:int=5)`, `api_get_orders(customer_id:str|None=None, limit:int=5)` [read]
All tools return compact JSON (short keys, truncated, no secrets). Mock data deterministic.

## MCP client manager (Worker B, `backend/app/mcp_client/manager.py`)
```python
class MCPManager:
    async def start(self) -> None            # spawn all servers over stdio
    async def stop(self) -> None
    async def list_tools(self) -> list[dict]  # [{"name","description","input_schema","server"}]
    async def call_tool(self, name: str, args: dict) -> dict  # {"ok":bool,"data":any,"error":str|None,"latency_ms":float}
```
No policy here; gateway does policy.

## Gateway (Worker A) REST, all JSON, JWT bearer except login
- `POST /auth/login {username,password}` -> `{access_token}`; seed users: viewer/analyst/admin (passwords from env `SEED_*_PASSWORD`)
- `GET /me`, `GET /tools` (role-filtered, with `write:bool`), `GET /services`
- `POST /chat {message}` -> `{reply, steps:[{tool,args,status,latency_ms}], pending_approval_ids:[], tokens:{in,out,cost_usd}}`
- `GET /approvals` , `POST /approvals/{id}/decide {approve:bool}` (admin or analyst per policy)
- `GET /audit?limit=` ; `GET /policy` , `PUT /policy` (admin)
- `GET /metrics` (Prometheus), `GET /healthz`
- Header `X-Request-ID` echoed; errors `{error,request_id}`.
Policy file `backend/policy.yaml`: role -> tool -> allow|approve|deny, default deny.
Gateway imports `from app.mcp_client.manager import MCPManager`.
