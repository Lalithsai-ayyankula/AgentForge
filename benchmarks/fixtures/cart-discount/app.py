from fastapi import FastAPI, Query
from pydantic import BaseModel

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


from pricing import subtotal


class Line(BaseModel):
    cents: int = Query(ge=0)
    quantity: int = Query(ge=1)


class Cart(BaseModel):
    lines: list[Line]
    code: str = ""


@app.post("/cart/quote")
def quote(cart: Cart):
    amount = subtotal(cart.lines)
    return {"subtotal_cents": amount, "discount_cents": 0, "total_cents": amount}
