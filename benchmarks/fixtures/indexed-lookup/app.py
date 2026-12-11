from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


ROWS = {f"item-{i}": i * 2 for i in range(4096)}


@app.get("/lookup")
def lookup(key: str):
    value = None
    examined = 0
    for name, item in ROWS.items():
        examined += 1
        if name == key:
            value = item
    return {"value": value, "examined": examined}
