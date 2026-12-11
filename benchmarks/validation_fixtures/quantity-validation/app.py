from fastapi import FastAPI, Query

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/quote")
def quote(quantity: int = Query(ge=1, le=25)):
    return {"quantity": quantity, "total": quantity * 3}
