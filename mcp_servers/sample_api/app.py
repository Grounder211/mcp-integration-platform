import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fastapi import FastAPI
from data import CUSTOMERS, ORDERS

app = FastAPI(title="sample business API")


@app.get("/customers")
def customers(limit: int = 5):
    return CUSTOMERS[: max(1, min(limit, 50))]


@app.get("/orders")
def orders(customer_id: str | None = None, limit: int = 5):
    r = [o for o in ORDERS if customer_id is None or o["customer_id"] == customer_id]
    return r[: max(1, min(limit, 50))]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("SAMPLE_API_PORT", "8101")))
