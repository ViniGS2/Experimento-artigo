"""Microsserviço de catálogo: devolve os dados descritivos de um produto.

Os endpoints são idênticos nos três cenários (A, B1 e B2); o que muda é como o
gateway os utiliza.
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from services.common import CATALOG_SIZE, simulate_work

app = FastAPI(title="catalog-service")


class IdList(BaseModel):
    ids: list[int]


def load_product(pid: int) -> dict:
    if not 1 <= pid <= CATALOG_SIZE:
        raise HTTPException(status_code=404, detail="produto inexistente")
    tag = simulate_work(f"catalog:{pid}")
    return {"id": pid, "name": f"Produto {pid}", "description": f"Descricao-{tag}"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/products/{pid}")
def get_product(pid: int):
    return load_product(pid)


@app.post("/products/batch")
def get_products(body: IdList):
    return [load_product(i) for i in body.ids]
