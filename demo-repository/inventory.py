from fastapi import FastAPI

app = FastAPI()
ITEMS = ["keyboard", "monitor", "mouse", "webcam"]


@app.get("/items")
def list_items(limit: int = 2, offset: int = 0):
    return {"items": ITEMS[:limit], "total": len(ITEMS)}

