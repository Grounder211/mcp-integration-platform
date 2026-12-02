import json
import threading
import time
import uuid
from .audit import connect

SCHEMA = """CREATE TABLE IF NOT EXISTS approvals(
 id TEXT PRIMARY KEY, ts REAL, username TEXT, role TEXT, tool TEXT, args TEXT,
 status TEXT, decided_by TEXT, decided_ts REAL, result TEXT);"""


class ApprovalStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        with self._lock, connect(path) as c:
            c.executescript(SCHEMA)

    def create(self, username: str, role: str, tool: str, args: dict) -> str:
        aid = uuid.uuid4().hex[:12]
        with self._lock, connect(self.path) as c:
            c.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (aid, time.time(), username, role, tool, json.dumps(args), "pending", None, None, None))
        return aid

    def get(self, aid: str) -> dict | None:
        with self._lock, connect(self.path) as c:
            r = c.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
        return self._row(r) if r else None

    def list(self, username: str | None = None) -> list[dict]:
        q, p = "SELECT * FROM approvals", ()
        if username:
            q, p = q + " WHERE username=?", (username,)
        with self._lock, connect(self.path) as c:
            rows = c.execute(q + " ORDER BY ts DESC LIMIT 200", p).fetchall()
        return [self._row(r) for r in rows]

    def decide(self, aid: str, approve: bool, by: str) -> bool:
        """Atomic pending -> approved/rejected. False if not pending."""
        with self._lock, connect(self.path) as c:
            cur = c.execute("UPDATE approvals SET status=?, decided_by=?, decided_ts=? WHERE id=? AND status='pending'",
                            ("approved" if approve else "rejected", by, time.time(), aid))
            return cur.rowcount == 1

    def finish(self, aid: str, status: str, result: str) -> None:
        with self._lock, connect(self.path) as c:
            c.execute("UPDATE approvals SET status=?, result=? WHERE id=?", (status, result[:500], aid))

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["args"] = json.loads(d["args"])
        return d
