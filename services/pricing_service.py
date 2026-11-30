"""Microsserviço de preços: devolve o preço de um produto."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from services.common import CATALOG_SIZE, simulate_work

app = FastAPI(title="pricing-service")


class IdList(BaseModel):
    ids: list[int]


def load_price(pid: int) -> dict:
    if not 1 <= pid <= CATALOG_SIZE:
        raise HTTPException(status_code=404, detail="produto inexistente")
    tag = simulate_work(f"price:{pid}")
    cents = 1000 + int(tag, 16) % 9000
    return {"id": pid, "price": cents / 100}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/prices/{pid}")
def get_price(pid: int):
    return load_price(pid)


@app.post("/prices/batch")
def get_prices(body: IdList):
    return [load_price(i) for i in body.ids]
