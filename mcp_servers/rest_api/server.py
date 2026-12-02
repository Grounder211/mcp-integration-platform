import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_api"))
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError
from common import mode, compact, err
from data import CUSTOMERS, ORDERS

mcp = FastMCP("rest_api")


class Cust(BaseModel):
    limit: int = Field(5, ge=1, le=50)


class Ord(BaseModel):
    customer_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{1,40}$")
    limit: int = Field(5, ge=1, le=50)


def _real(path: str, params: dict):
    import httpx
    base = os.environ.get("REST_API_BASE_URL", "http://127.0.0.1:8101")
    r = httpx.get(base + path, params={k: v for k, v in params.items() if v is not None}, timeout=8)
    r.raise_for_status()
    return r.json()


@mcp.tool()
def api_get_customers(limit: int = 5) -> str:
    """List customers from the business API."""
    try:
        a = Cust(limit=limit)
        d = CUSTOMERS[: a.limit] if mode("rest_api") == "mock" else _real("/customers", {"limit": a.limit})
        return compact(d)
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


@mcp.tool()
def api_get_orders(customer_id: str | None = None, limit: int = 5) -> str:
    """List orders, optionally for one customer."""
    try:
        a = Ord(customer_id=customer_id, limit=limit)
        if mode("rest_api") == "mock":
            d = [o for o in ORDERS if a.customer_id is None or o["customer_id"] == a.customer_id][: a.limit]
        else:
            d = _real("/orders", {"customer_id": a.customer_id, "limit": a.limit})
        return compact(d)
    except ValidationError:
        return err("invalid arguments")
    except Exception as e:
        return err(str(e))


if __name__ == "__main__":
    mcp.run("stdio")
