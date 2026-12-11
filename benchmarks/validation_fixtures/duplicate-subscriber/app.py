from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


class Record(BaseModel):
    email: str


RECORDS = []


@app.post("/subscribers", status_code=201)
def subscribe(record: Record):
    key = record.email.strip().casefold()
    if any(value.strip().casefold() == key for value in RECORDS):
        raise HTTPException(409, "Subscriber already exists")
    RECORDS.append(record.email)
    return {"email": record.email}

@app.get("/subscribers")
def subscribers():
    return {"items": RECORDS}
