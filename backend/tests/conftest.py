import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

POLICY_SRC = Path(__file__).resolve().parents[1] / "policy.yaml"
SECRET = "test-secret-that-is-definitely-32-chars-long!!"


class FakeManager:
    """Implements the MCPManager contract; failures scriptable."""
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.fail_first = 0
        self.always_fail = False
        self.payloads: dict[str, object] = {}

    async def start(self): ...
    async def stop(self): ...

    async def list_tools(self):
        names = {"github": ["github_list_repos", "github_list_issues", "github_list_prs"],
                 "gmail": ["gmail_search", "gmail_create_draft"], "rest_api": ["api_get_customers", "api_get_orders"],
                 "gdrive": ["drive_search", "drive_read"], "postgres": ["pg_run_named_query", "pg_list_queries"]}
        return [{"name": n, "description": n, "input_schema": {"properties": {}}, "server": srv}
                for srv, ns in names.items() for n in ns]

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if self.always_fail or self.fail_first > 0:
            self.fail_first -= 1
            return {"ok": False, "data": None, "error": "boom", "latency_ms": 1.0}
        return {"ok": True, "data": self.payloads.get(name, {"n": name, "r": [1, 2]}), "error": None, "latency_ms": 1.0}


@pytest.fixture
def settings(tmp_path):
    pol = tmp_path / "policy.yaml"
    shutil.copy(POLICY_SRC, pol)
    return Settings(jwt_secret=SECRET, seed_viewer_password="viewerpw", seed_analyst_password="analystpw",
                    seed_admin_password="adminpw", db_path=str(tmp_path / "g.db"), policy_path=str(pol),
                    rate_limit_per_min=1000, retry_backoff_s=0.0, bcrypt_rounds=4, _env_file=None)


@pytest.fixture
def manager():
    return FakeManager()


@pytest.fixture
def make_client(settings, manager):
    def _mk(**over):
        st = settings.model_copy(update=over)
        return TestClient(create_app(st, manager=manager))
    return _mk


@pytest.fixture
def client(make_client):
    return make_client()


def login(client, user):
    r = client.post("/auth/login", json={"username": user, "password": f"{user}pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def H(client):
    return {u: login(client, u) for u in ("viewer", "analyst", "admin")}
