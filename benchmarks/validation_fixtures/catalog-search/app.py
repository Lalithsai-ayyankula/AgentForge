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
    term, group = q.strip().casefold(), category.strip().casefold()
    return {"items": [item for item in CATALOG if term in item["name"].casefold()
                      and (not group or item["category"].casefold() == group)]}
