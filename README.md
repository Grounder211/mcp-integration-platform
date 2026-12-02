# MCP Gateway: secure agentic AI over MCP

FastAPI gateway + LangGraph agent + 5 FastMCP stdio servers (github, postgres, gdrive, gmail, rest_api), JWT/RBAC, YAML policy with human approval for writes, Prometheus/Grafana, React dashboard. Everything is **mock by default**.

**Cost = $0.** Free/OSS only, mock LLM, mock integrations, no cloud accounts, no paid API calls.

## Quickstart
```bash
cp .env.example .env            # seed passwords, JWT secret (never commit real values)
uv sync
uv run uvicorn app.main:app --app-dir backend --port 8000
cd frontend && npm install && npm run dev   # http://localhost:5173 (proxies /api -> :8000)
```
Docker (optional): `docker compose -f deploy/docker-compose.yml up --build` -> UI :8080, API :8000, Prometheus :9090, Grafana :3000.
Login as `viewer`, `analyst` or `admin` using the `SEED_*_PASSWORD` values.

## Security model
- AuthN: JWT bearer; in the browser it lives in sessionStorage only.
- AuthZ: role -> tool -> `allow|approve|deny` in `backend/policy.yaml`, default deny, enforced in the gateway (not in the prompt, not in MCP servers).
- Writes: `gmail_create_draft` needs approval; no send tool exists. Postgres uses named parameterized queries via a SELECT-only DB role.
- Tool outputs are compact and secret-free; every call is audited with request id.

## Tests
```bash
uv run pytest backend/tests          # backend + MCP tests
cd frontend && npx tsc --noEmit && npm run build
```
Docs: `docs/architecture.md`, `docs/interview_notes.md`, `docs/aws-azure.md`.

## Screenshots
Captured from the Docker stack in mock mode (all data synthetic). Demo logins are `viewer`, `analyst`, `admin` with the demo passwords in `deploy/docker-compose.yml`; change them for anything beyond local use.

**Viewer: allowed and denied calls, and role-filtered tools (5 of 11)**

![Chat](docs/screenshots/01-chat-allowed-and-denied.jpg)
![Viewer tools](docs/screenshots/02-tools-viewer-5-of-11.jpg)

**Analyst: all 11 tools (WRITE badge), write queued for human approval, self-approval blocked**

![Analyst tools](docs/screenshots/03-tools-analyst-with-write-badge.jpg)
![Queued](docs/screenshots/04-write-queued-for-approval.jpg)
![Self-approval blocked](docs/screenshots/05-self-approval-blocked-403.jpg)
![Audit admin only](docs/screenshots/06-audit-admin-only-for-analyst.jpg)

**Admin: append-only audit trail (email and body redacted), policy editor, and Grafana**

![Audit](docs/screenshots/07-audit-trail-admin-redacted.jpg)
![Policy](docs/screenshots/08-policy-editor-admin.jpg)
![Grafana](docs/screenshots/09-grafana-live-metrics.jpg)

Full engineering report: [docs/REPORT.md](docs/REPORT.md) · Interview prep: [docs/INTERVIEW_CHEATSHEET.md](docs/INTERVIEW_CHEATSHEET.md)
