from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


CATALOG = [
    {"name": "Desk Lamp", "category": "home"},
    {"name": "Desk Mat", "category": "office"},
    {"name": "Lamp Shade", "category": "home"},
]

@app.get("/catalog")
def get_catalog(q: str = "", category: str = ""):
    return {"items": CATALOG}
