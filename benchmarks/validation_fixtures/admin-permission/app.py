from fastapi import FastAPI, Header, HTTPException

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


ROLES = {"demo-admin": "admin", "demo-viewer": "viewer"}


@app.get("/admin/summary")
def summary(x_demo_identity: str | None = Header(default=None)):
    role = ROLES.get(x_demo_identity)
    if role is None:
        raise HTTPException(401, "Authentication required")
    if role != "admin":
        raise HTTPException(403, "Admin role required")
    return {"active": 4}
