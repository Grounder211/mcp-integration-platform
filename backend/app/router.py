"""Deterministic keyword router: zero LLM tokens for obvious requests."""
import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_REPO = re.compile(r"\b([\w.-]+/[\w.-]+)\b")


def route(msg: str) -> list[dict] | None:
    m = msg.lower()
    repo = _REPO.search(msg)
    state = "closed" if "closed" in m else "open"
    if "draft" in m and _EMAIL.search(msg):
        subj = re.search(r"subject[:\s]+(.+?)(?:\s+body[:\s]|$)", msg, re.I | re.S)
        body = re.search(r"body[:\s]+(.+)$", msg, re.I | re.S)
        if subj and body:
            return [{"tool": "gmail_create_draft", "args": {
                "to": _EMAIL.search(msg).group(0), "subject": subj.group(1).strip(), "body": body.group(1).strip()}}]
        return None
    if re.search(r"\b(repos|repositories)\b", m):
        return [{"tool": "github_list_repos", "args": {}}]
    if re.search(r"\bissues?\b", m) and repo:
        return [{"tool": "github_list_issues", "args": {"repo": repo.group(1), "state": state}}]
    if re.search(r"\b(prs?|pull requests?)\b", m) and repo:
        return [{"tool": "github_list_prs", "args": {"repo": repo.group(1), "state": state}}]
    if "customers" in m:
        return [{"tool": "api_get_customers", "args": {}}]
    if "orders" in m:
        return [{"tool": "api_get_orders", "args": {}}]
    if re.search(r"\b(named )?quer(y|ies)\b", m) and "list" in m:
        return [{"tool": "pg_list_queries", "args": {}}]
    q = re.search(r"(?:search|find)\s+(?:my\s+)?(?:(drive|files?|emails?|gmail|inbox)\b)?\s*(?:for\s+)?(.+)", msg, re.I)
    if q and q.group(1):
        tool = "drive_search" if q.group(1).lower() in ("drive", "file", "files") else "gmail_search"
        return [{"tool": tool, "args": {"query": q.group(2).strip()[:200]}}]
    return None
