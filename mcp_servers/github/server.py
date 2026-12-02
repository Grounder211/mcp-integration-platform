import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from typing import Literal
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError
from common import mode, compact, err, NotConfigured

mcp = FastMCP("github")

MOCK_REPOS = [
    {"n": "acme/api", "d": "Core API", "st": 42, "lang": "Python"},
    {"n": "acme/web", "d": "Web frontend", "st": 17, "lang": "TypeScript"},
    {"n": "acme/infra", "d": "Terraform modules", "st": 5, "lang": "HCL"},
]
MOCK_ISSUES = {
    "acme/api": [
        {"id": 101, "t": "Timeout on /orders", "s": "open", "by": "alice"},
        {"id": 99, "t": "Add pagination", "s": "closed", "by": "bob"},
        {"id": 103, "t": "Rate limit headers", "s": "open", "by": "carol"},
    ],
    "acme/web": [{"id": 12, "t": "Dark mode glitch", "s": "open", "by": "dan"}],
    "acme/infra": [],
}
MOCK_PRS = {
    "acme/api": [
        {"id": 210, "t": "Fix order timeout", "s": "open", "by": "alice"},
        {"id": 205, "t": "Bump deps", "s": "closed", "by": "bot"},
    ],
    "acme/web": [{"id": 40, "t": "Theme tokens", "s": "open", "by": "dan"}],
    "acme/infra": [],
}


class RepoArgs(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
    state: Literal["open", "closed", "all"] = "open"


def _filter(items, state):
    return [i for i in items if state == "all" or i["s"] == state]


def _real_get(path: str, params: dict | None = None):
    import httpx
    tok = os.environ.get("GITHUB_TOKEN")
    if not tok:
        raise NotConfigured("GITHUB_TOKEN not configured")
    r = httpx.get("https://api.github.com" + path, params=params, timeout=8,
                  headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
    if r.status_code in (401, 403, 404, 422):  # client errors never succeed on retry
        raise RuntimeError(f"permanent: GitHub {r.status_code} (check repo name, token scope or access)")
    r.raise_for_status()
    return r.json()


@mcp.tool()
def github_list_repos() -> str:
    """List repositories (read-only)."""
    try:
        if mode("github") == "mock":
            return compact(MOCK_REPOS)
        d = _real_get("/user/repos", {"per_page": 20})
        return compact([{"n": x["full_name"], "d": (x.get("description") or "")[:80],
                         "st": x["stargazers_count"], "lang": x.get("language")} for x in d])
    except Exception as e:
        return err(str(e))


def _issues_or_prs(kind: str, repo: str, state: str) -> str:
    try:
        a = RepoArgs(repo=repo, state=state)
        if mode("github") == "mock":
            src = MOCK_ISSUES if kind == "issues" else MOCK_PRS
            return compact(_filter(src.get(a.repo, []), a.state))
        d = _real_get(f"/repos/{a.repo}/{'issues' if kind == 'issues' else 'pulls'}",
                      {"state": a.state, "per_page": 20})
        if kind == "issues":
            d = [x for x in d if "pull_request" not in x]
        return compact([{"id": x["number"], "t": x["title"][:80], "s": x["state"],
                         "by": x["user"]["login"]} for x in d])
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


@mcp.tool()
def github_list_issues(repo: str, state: str = "open") -> str:
    """List issues for 'owner/name'. state: open|closed|all."""
    return _issues_or_prs("issues", repo, state)


@mcp.tool()
def github_list_prs(repo: str, state: str = "open") -> str:
    """List pull requests for 'owner/name'. state: open|closed|all."""
    return _issues_or_prs("prs", repo, state)


if __name__ == "__main__":
    mcp.run("stdio")
