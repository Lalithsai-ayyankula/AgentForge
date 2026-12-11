from fastapi import FastAPI, Header

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


ROLES = {"demo-admin": "admin", "demo-viewer": "viewer"}


@app.get("/admin/summary")
def summary(x_demo_identity: str | None = Header(default=None)):
    return {"active": 4}
