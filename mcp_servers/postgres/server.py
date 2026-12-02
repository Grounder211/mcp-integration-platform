import os, sys, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
import yaml
from mcp.server.fastmcp import FastMCP
from common import mode, compact, err, NotConfigured

mcp = FastMCP("postgres")
QUERIES = yaml.safe_load((Path(__file__).parent / "queries.yaml").read_text())["queries"]

MOCK = {
    "customers_by_country": lambda p: [r for r in [
        {"id": "c1", "name": "Ada Lovelace", "country": "GB"},
        {"id": "c2", "name": "Grace Hopper", "country": "US"},
        {"id": "c3", "name": "Linus T", "country": "US"}] if r["country"].upper() == p["country"].upper()],
    "recent_orders": lambda p: [
        {"id": f"o{i}", "customer_id": f"c{(i % 3) + 1}", "total": 10.0 * i, "status": "paid"}
        for i in range(6, 0, -1)][: p["limit"]],
    "order_totals_by_status": lambda p: [
        {"status": "paid", "n": 4, "revenue": 150.0}, {"status": "pending", "n": 2, "revenue": 45.0}],
}


def _validate(spec: dict, params: dict) -> dict:
    if not isinstance(params, dict):
        raise ValueError("params must be object")
    extra = set(params) - set(spec)
    if extra:
        raise ValueError("unknown params")
    out = {}
    for k, s in spec.items():
        if k not in params:
            raise ValueError(f"missing param {k}")
        v = params[k]
        if s["type"] == "int":
            if isinstance(v, bool) or not isinstance(v, int) or not s["min"] <= v <= s["max"]:
                raise ValueError(f"bad param {k}")
        else:
            if not isinstance(v, str) or not re.fullmatch(s["pattern"], v):
                raise ValueError(f"bad param {k}")
        out[k] = v
    return out


def _real(sql: str, p: dict):
    import psycopg
    from psycopg.rows import dict_row
    dsn = os.environ.get("POSTGRES_DSN")
    if not dsn:
        raise NotConfigured("POSTGRES_DSN not configured")
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as c:
        c.read_only = True
        with c.cursor() as cur:
            cur.execute(sql, p)
            return cur.fetchmany(50)


@mcp.tool()
def pg_list_queries() -> str:
    """List available named queries and their params."""
    return compact([{"name": k, "d": v["description"], "params": list(v["params"])}
                    for k, v in QUERIES.items()])


@mcp.tool()
def pg_run_named_query(name: str, params: dict | None = None) -> str:
    """Run an allowlisted named query (see pg_list_queries). Never free SQL."""
    try:
        q = QUERIES.get(name) if isinstance(name, str) else None
        if q is None:
            return err("unknown query name")
        p = _validate(q["params"], params or {})
        rows = MOCK[name](p) if mode("postgres") == "mock" else _real(q["sql"], p)
        return compact(rows)
    except Exception as e:
        return err(str(e))


if __name__ == "__main__":
    mcp.run("stdio")
