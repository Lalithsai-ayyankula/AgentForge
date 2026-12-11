from fastapi import FastAPI, Query

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/checkout")
def checkout(subtotal_cents: int = Query(ge=0)):
    shipping = 499 if subtotal_cents < 5000 else 0
    return {"subtotal_cents": subtotal_cents, "shipping_cents": shipping, "total_cents": subtotal_cents + shipping}
