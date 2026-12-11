from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


ROWS = {f"item-{i}": i * 2 for i in range(4096)}


@app.get("/lookup")
def lookup(key: str):
    return {"value": ROWS.get(key), "examined": 1}
