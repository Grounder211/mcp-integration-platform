# Build context = repo root (see deploy/docker-compose.yml)
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project || uv sync --no-dev
COPY backend/ ./backend/
COPY mcp_servers/ ./mcp_servers/
ENV PYTHONPATH=/srv/backend:/srv PATH="/srv/.venv/bin:$PATH"
RUN useradd -r -u 10001 app && chown -R app /srv
USER app
ENV DB_PATH=/srv/data/gateway.db POLICY_PATH=/srv/backend/policy.yaml
RUN mkdir -p /srv/data && chown app /srv/data
EXPOSE 8000
WORKDIR /srv/backend
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000"]
