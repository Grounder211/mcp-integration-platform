#!/usr/bin/env bash
# Runs backend (real MCP servers as subprocesses) + frontend dev server using MCP/.env
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Missing .env: cp .env.example .env and fill it"; exit 1; }
set -a; . ./.env; set +a
export DB_PATH="$PWD/backend/data/gateway.db" POLICY_PATH="$PWD/backend/policy.yaml"
mkdir -p backend/data
(cd backend && uv run --project .. uvicorn app.main:app_factory --factory --port 8010) &
(cd frontend && BACKEND_URL=http://localhost:8010 npx vite --port 5180 --strictPort) &
wait
