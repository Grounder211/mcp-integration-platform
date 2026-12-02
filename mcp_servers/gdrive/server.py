import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError
from common import mode, compact, err, NotConfigured

mcp = FastMCP("gdrive")
DOCS = {
    "f1": {"name": "Q3 Roadmap", "type": "doc", "text": "Q3 roadmap: ship MCP gateway, add approvals, improve audit logging. Owners: platform team."},
    "f2": {"name": "Onboarding Guide", "type": "doc", "text": "Welcome! Step 1: get access. Step 2: read the runbook. Step 3: join standup."},
    "f3": {"name": "Sales Forecast", "type": "sheet", "text": "Region,Forecast\nEMEA,120\nAMER,200\nAPAC,90"},
}


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(5, ge=1, le=20)


class Read(BaseModel):
    file_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    max_chars: int = Field(2000, ge=1, le=2000)


@mcp.tool()
def drive_search(query: str, limit: int = 5) -> str:
    """Search Drive files by name/content."""
    try:
        a = Search(query=query, limit=limit)
        if mode("gdrive") != "mock":
            raise NotConfigured("gdrive real mode not configured")
        q = a.query.lower()
        r = [{"id": k, "n": v["name"], "ty": v["type"]} for k, v in DOCS.items()
             if q in v["name"].lower() or q in v["text"].lower()]
        return compact(r[: a.limit])
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


@mcp.tool()
def drive_read(file_id: str, max_chars: int = 2000) -> str:
    """Read file text content (truncated)."""
    try:
        a = Read(file_id=file_id, max_chars=max_chars)
        if mode("gdrive") != "mock":
            raise NotConfigured("gdrive real mode not configured")
        d = DOCS.get(a.file_id)
        if not d:
            return err("file not found")
        return compact({"id": a.file_id, "n": d["name"], "text": d["text"][: min(a.max_chars, 1200)]})
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


if __name__ == "__main__":
    mcp.run("stdio")
