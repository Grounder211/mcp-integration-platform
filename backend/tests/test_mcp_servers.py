import asyncio
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.mcp_client.manager import MCPManager  # noqa: E402

EXPECTED = {"github_list_repos", "github_list_issues", "github_list_prs", "pg_run_named_query",
            "pg_list_queries", "drive_search", "drive_read", "gmail_search", "gmail_create_draft",
            "api_get_customers", "api_get_orders"}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    for s in ("GITHUB", "POSTGRES", "GDRIVE", "GMAIL", "REST_API"):
        monkeypatch.setenv(f"{s}_MODE", "mock")
    monkeypatch.setenv("GMAIL_DRAFTS_FILE", str(tmp_path / "drafts.jsonl"))


def run_with(fn, **kw):
    async def go():
        m = MCPManager(**kw)
        await m.start()
        try:
            return await fn(m)
        finally:
            await m.stop()
    return asyncio.run(go())


def test_discovery_exact():
    async def f(m):
        return await m.list_tools()
    tools = run_with(f)
    names = [t["name"] for t in tools]
    assert set(names) == EXPECTED and len(names) == len(EXPECTED)
    assert all(t["input_schema"] and t["server"] for t in tools)
    assert not any("send" in n for n in names)


CASES = [
    ("github_list_repos", {}),
    ("github_list_issues", {"repo": "acme/api"}),
    ("github_list_prs", {"repo": "acme/api", "state": "all"}),
    ("pg_list_queries", {}),
    ("pg_run_named_query", {"name": "recent_orders", "params": {"limit": 3}}),
    ("pg_run_named_query", {"name": "customers_by_country", "params": {"country": "US"}}),
    ("drive_search", {"query": "roadmap"}),
    ("drive_read", {"file_id": "f1"}),
    ("gmail_search", {"query": "invoice"}),
    ("gmail_create_draft", {"to": "a@b.com", "subject": "hi", "body": "yo"}),
    ("api_get_customers", {"limit": 2}),
    ("api_get_orders", {"customer_id": "c2", "limit": 3}),
]


def test_each_tool_mock():
    async def f(m):
        return [(n, await m.call_tool(n, a)) for n, a in CASES]
    for n, r in run_with(f):
        assert r["ok"] is True, (n, r)
        assert r["data"] not in (None, "")
        assert len(str(r["data"])) <= 1600
        assert r["latency_ms"] >= 0


def test_draft_written_locally(tmp_path):
    async def f(m):
        return await m.call_tool("gmail_create_draft", {"to": "a@b.com", "subject": "s", "body": "b"})
    r = run_with(f)
    assert r["ok"] and r["data"]["status"] == "draft_saved"
    assert (tmp_path / "drafts.jsonl").exists()


BAD = [
    ("github_list_issues", {"repo": "no-slash"}),
    ("github_list_issues", {"repo": "a/b", "state": "bogus"}),
    ("drive_search", {"query": "x", "limit": 999}),
    ("drive_read", {"file_id": "../etc/passwd"}),
    ("gmail_create_draft", {"to": "not-an-email", "subject": "s", "body": "b"}),
    ("gmail_search", {"query": ""}),
    ("api_get_customers", {"limit": 0}),
    ("api_get_orders", {"customer_id": "c1; DROP", "limit": 2}),
    ("api_get_customers", {"limit": "abc"}),
]


def test_bad_args_rejected():
    async def f(m):
        return [(n, await m.call_tool(n, a)) for n, a in BAD]
    for n, r in run_with(f):
        assert r["ok"] is False, (n, r)


def test_postgres_rejects_unknown_and_injection():
    inj = [
        {"name": "DROP TABLE customers", "params": {}},
        {"name": "SELECT * FROM users", "params": {}},
        {"name": "recent_orders; DROP TABLE orders", "params": {"limit": 1}},
        {"name": "customers_by_country", "params": {"country": "US' OR '1'='1"}},
        {"name": "customers_by_country", "params": {"country": "US", "extra": "1"}},
        {"name": "recent_orders", "params": {"limit": "1; DROP TABLE orders"}},
        {"name": "recent_orders", "params": {"limit": 9999}},
        {"name": "recent_orders", "params": {}},
    ]

    async def f(m):
        return [await m.call_tool("pg_run_named_query", a) for a in inj]
    for r in run_with(f):
        assert r["ok"] is False, r


def test_failure_and_timeout():
    async def f(m):
        return await m.call_tool("nope_tool", {}), await m.call_tool("github_list_repos", {})
    unknown, slow = run_with(f, timeout=1e-6)
    assert unknown["ok"] is False and slow["ok"] is False
    assert set(slow) == {"ok", "data", "error", "latency_ms"}


def test_real_mode_unconfigured_returns_error(monkeypatch):
    monkeypatch.setenv("GITHUB_MODE", "real")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    async def f(m):
        return await m.call_tool("github_list_repos", {})
    r = run_with(f)
    assert r["ok"] is False and "not configured" in r["error"]
