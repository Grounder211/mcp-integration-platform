import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError
from common import mode, compact, err, NotConfigured

# NOTE: no send tool exists in this server, by design.
mcp = FastMCP("gmail")
MSGS = [
    {"id": "m1", "from": "boss@acme.com", "subj": "Quarterly review", "snip": "Please prepare the Q3 review deck."},
    {"id": "m2", "from": "billing@vendor.com", "subj": "Invoice 4411", "snip": "Your invoice is attached."},
    {"id": "m3", "from": "hr@acme.com", "subj": "Benefits enrollment", "snip": "Enrollment closes Friday."},
]
DRAFT_FILE = Path(os.environ.get("GMAIL_DRAFTS_FILE", Path(__file__).parent / "drafts.mock.jsonl"))


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(5, ge=1, le=20)


class Draft(BaseModel):
    to: str = Field(pattern=r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$", max_length=200)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(max_length=5000)


@mcp.tool()
def gmail_search(query: str, limit: int = 5) -> str:
    """Search mailbox (read-only)."""
    try:
        a = Search(query=query, limit=limit)
        if mode("gmail") != "mock":
            raise NotConfigured("gmail real mode not configured")
        q = a.query.lower()
        r = [m for m in MSGS if q in (m["from"] + m["subj"] + m["snip"]).lower()]
        return compact(r[: a.limit])
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


@mcp.tool()
def gmail_create_draft(to: str, subject: str, body: str) -> str:
    """Create a DRAFT only (never sends). Mock mode writes a local file."""
    try:
        a = Draft(to=to, subject=subject, body=body)
        if mode("gmail") != "mock":
            raise NotConfigured("gmail real mode not configured")
        did = f"d{int(time.time() * 1000)}"
        with DRAFT_FILE.open("a") as f:
            f.write(json.dumps({"id": did, **a.model_dump()}) + "\n")
        return compact({"id": did, "status": "draft_saved", "to": a.to})
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


if __name__ == "__main__":
    mcp.run("stdio")
