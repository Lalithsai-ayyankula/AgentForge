from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


import sqlite3
from contextlib import closing


@app.post("/transfer")
def transfer(target: int):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, balance INTEGER)")
        db.executemany("INSERT INTO accounts VALUES (?, ?)", [(1, 10), (2, 2)])
        db.commit()
        return apply_transfer(db, target)


def apply_transfer(db, target):
    success = False
    if target != 1:
        try:
            with db:
                db.execute("UPDATE accounts SET balance = balance - 3 WHERE id = 1")
                if db.execute("UPDATE accounts SET balance = balance + 3 WHERE id = ?", (target,)).rowcount != 1:
                    raise LookupError
            success = True
        except LookupError:
            success = False
    balances = dict(db.execute("SELECT id, balance FROM accounts").fetchall())
    return {"transferred": success, "source_balance": balances[1], "target_balance": balances[2]}
