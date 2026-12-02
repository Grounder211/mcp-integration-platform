"""Shared helpers for MCP servers. Secrets come only from process env; never echoed."""
import json
import os
from typing import Any

MAX_CHARS = 1500


def mode(service: str) -> str:
    return os.environ.get(f"{service.upper()}_MODE", "mock").lower()


def compact(obj: Any, limit: int = MAX_CHARS) -> str:
    """Compact JSON, truncated to limit chars (shrinks list tail first)."""
    def dump(o):
        return json.dumps(o, separators=(",", ":"), ensure_ascii=False, default=str)
    s = dump(obj)
    if len(s) <= limit:
        return s
    if isinstance(obj, list):
        items = list(obj)
        while items and len(dump(items)) > limit - 20:
            items.pop()
        return dump(items)[:-1] + ',"...+"]' if items else "[]"
    return s[: limit - 3] + "..."


def err(msg: str) -> str:
    return compact({"error": msg[:200]})


class NotConfigured(RuntimeError):
    pass
