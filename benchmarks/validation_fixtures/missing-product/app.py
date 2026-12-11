from fastapi import FastAPI, HTTPException

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


from fastapi import Path

PRODUCTS = {1: "keyboard", 2: "monitor"}


@app.get("/products/{product_id}")
def product(product_id: int = Path(gt=0)):
    if product_id not in PRODUCTS:
        raise HTTPException(404, "Product not found")
    return {"id": product_id, "name": PRODUCTS[product_id]}
