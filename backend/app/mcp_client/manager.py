"""MCPManager: spawns the stdio MCP servers and proxies tool calls. No policy here."""
import asyncio
import os
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(os.environ.get("MCP_SERVERS_DIR", Path(__file__).resolve().parents[3] / "mcp_servers"))
SERVERS = ["github", "postgres", "gdrive", "gmail", "rest_api"]
CALL_TIMEOUT = 10.0
# Only these env vars are forwarded to server processes (secrets stay server-side).
_PASS = ("PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR")


class MCPManager:
    def __init__(self, servers: list[str] | None = None, timeout: float = CALL_TIMEOUT,
                 command: str | None = None):
        self.servers = servers or SERVERS
        self.timeout = timeout
        self.command = command or sys.executable
        self._stack: AsyncExitStack | None = None
        self._sessions: dict[str, ClientSession] = {}
        self._tool_server: dict[str, str] = {}
        self._tools_cache: list[dict] | None = None

    def _env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k in _PASS or k.endswith("_MODE")
               or k.startswith(("GITHUB_", "POSTGRES_", "GDRIVE_", "GMAIL_", "REST_API_"))}
        return env

    async def start(self) -> None:
        if self._stack:
            return
        self._stack = AsyncExitStack()
        for s in self.servers:
            params = StdioServerParameters(command=self.command, args=[str(ROOT / s / "server.py")],
                                           env=self._env())
            try:
                r, w = await self._stack.enter_async_context(stdio_client(params))
                sess = await self._stack.enter_async_context(ClientSession(r, w))
                await asyncio.wait_for(sess.initialize(), self.timeout)
                self._sessions[s] = sess
            except Exception:
                continue  # server unavailable; its tools simply absent
        self._tools_cache = None

    async def stop(self) -> None:
        if self._stack:
            try:
                await self._stack.aclose()
            except Exception:
                pass
        self._stack, self._sessions, self._tools_cache = None, {}, None
        self._tool_server = {}

    async def list_tools(self) -> list[dict]:
        if self._tools_cache is not None:
            return self._tools_cache
        out: list[dict] = []
        for s, sess in self._sessions.items():
            try:
                res = await asyncio.wait_for(sess.list_tools(), self.timeout)
            except Exception:
                continue
            for t in res.tools:
                out.append({"name": t.name, "description": t.description or "",
                            "input_schema": t.inputSchema, "server": s})
                self._tool_server[t.name] = s
        self._tools_cache = out
        return out

    async def call_tool(self, name: str, args: dict) -> dict:
        t0 = time.perf_counter()

        def res(ok, data=None, error=None):
            return {"ok": ok, "data": data, "error": error,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        try:
            if not self._tool_server:
                await self.list_tools()
            srv = self._tool_server.get(name)
            if srv is None:
                return res(False, error=f"unknown tool: {name}")
            r = await asyncio.wait_for(self._sessions[srv].call_tool(name, args or {}), self.timeout)
            text = "".join(getattr(c, "text", "") for c in r.content)
            if r.isError:
                return res(False, error=text[:300] or "tool error")
            import json
            try:
                data = json.loads(text)
            except Exception:
                data = text
            if isinstance(data, dict) and set(data) == {"error"}:
                return res(False, error=str(data["error"])[:300])
            return res(True, data)
        except asyncio.TimeoutError:
            return res(False, error=f"timeout after {self.timeout}s")
        except Exception as e:
            return res(False, error=f"{type(e).__name__}: {str(e)[:200]}")
