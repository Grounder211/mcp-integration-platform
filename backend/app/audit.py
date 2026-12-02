import json
import sqlite3
import threading
import time
from .logging_setup import redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, request_id TEXT, trace_id TEXT,
 username TEXT, role TEXT, tool TEXT, args TEXT, decision TEXT, status TEXT,
 latency_ms REAL, error TEXT, flagged INTEGER DEFAULT 0, via TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
 BEGIN SELECT RAISE(ABORT,'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
 BEGIN SELECT RAISE(ABORT,'audit log is append-only'); END;
"""


def connect(path: str) -> sqlite3.Connection:
    c = sqlite3.connect(path, check_same_thread=False, timeout=10)
    c.row_factory = sqlite3.Row
    return c


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        with self._lock, connect(path) as c:
            c.executescript(SCHEMA)

    def record(self, *, request_id="", trace_id="", user="", role="", tool="", args=None,
               decision="", status="", latency_ms=0.0, error=None, flagged=False, via="agent") -> None:
        red = json.dumps(redact(args or {}), default=str)[:1000]
        with self._lock, connect(self.path) as c:
            c.execute("INSERT INTO audit(ts,request_id,trace_id,username,role,tool,args,decision,status,"
                      "latency_ms,error,flagged,via) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (time.time(), request_id, trace_id, user, role, tool, red, decision, status,
                       latency_ms, redact(error) if isinstance(error, str) else error, int(flagged), via))

    def list(self, limit: int = 100) -> list[dict]:
        with self._lock, connect(self.path) as c:
            rows = c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
