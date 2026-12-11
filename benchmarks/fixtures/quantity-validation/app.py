from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/quote")
def quote(quantity: int):
    return {"quantity": quantity, "total": quantity * 3}
