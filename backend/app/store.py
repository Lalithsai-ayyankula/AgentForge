import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from . import learning


def now():
    return datetime.now(UTC).isoformat()


class Conflict(Exception):
    pass


class Store:
    def __init__(self, database=None):
        self.database = database

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database or os.getenv("AGENTFORGE_DB", "agentforge.sqlite3"))
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def init(self):
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS repositories (
                    id TEXT PRIMARY KEY, policy TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, repository TEXT REFERENCES repositories(id),
                    status TEXT NOT NULL, data TEXT NOT NULL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY, task TEXT REFERENCES tasks(id),
                    status TEXT NOT NULL, at TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_task ON events(task, seq);
                CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status, updated);
                CREATE TABLE IF NOT EXISTS archived_runs (
                    id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS learning_proposals (
                    id TEXT PRIMARY KEY, created TEXT NOT NULL, status TEXT NOT NULL,
                    digest TEXT NOT NULL, proposal TEXT NOT NULL,
                    actor TEXT, decided TEXT, validation TEXT
                );
            """)
            db.execute("INSERT OR IGNORE INTO repositories VALUES (?,?)", (
                "demo", json.dumps({"files": ["inventory.py"], "branch": None}),
            ))

    def register(self, repo, policy):
        with self.connect() as db:
            db.execute("INSERT INTO repositories VALUES (?,?)", (repo, json.dumps(policy)))

    def repositories(self):
        with self.connect() as db:
            return [{"id": row["id"], **json.loads(row["policy"])}
                    for row in db.execute("SELECT * FROM repositories ORDER BY id")]

    def repository(self, repo):
        with self.connect() as db:
            row = db.execute("SELECT policy FROM repositories WHERE id=?", (repo,)).fetchone()
            if row is None:
                raise KeyError(repo)
            return json.loads(row["policy"])

    def create(self, repo, data):
        task = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO tasks VALUES (?,?,?,?,?)",
                       (task, repo, "spec_queued", json.dumps(data), now()))
            self.event(db, task, "spec_queued", {"actor": data["actor"]})
        return self.get(task)

    @staticmethod
    def event(db, task, status, data):
        db.execute("INSERT INTO events(task,status,at,data) VALUES (?,?,?,?)",
                   (task, status, now(), json.dumps(data)))

    @staticmethod
    def decode(row):
        if row is None:
            raise KeyError("task")
        return {**json.loads(row["data"]), "id": row["id"], "repository": row["repository"],
                "status": row["status"], "updated": row["updated"]}

    def get(self, task):
        with self.connect() as db:
            return self.decode(db.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone())

    def listing(self, limit, offset):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM tasks ORDER BY updated DESC LIMIT ? OFFSET ?", (limit, offset))
            return [self.decode(row) for row in rows]

    def events(self, task, after=0):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM events WHERE task=? AND seq>? ORDER BY seq", (task, after))
            return [{**dict(row), "data": json.loads(row["data"])} for row in rows]

    def transition(self, task, expected, status, changes=None, evidence=None, version=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
            current = self.decode(row)
            if current["status"] not in expected or (version is not None and current["updated"] != version):
                raise Conflict("Task state changed. Refresh and try again.")
            data = json.loads(row["data"])
            if changes and changes.get("run_id") and current.get("run_id"):
                db.execute("INSERT INTO archived_runs VALUES (?,?)",
                           (current["run_id"], json.dumps(current)))
            data.update(changes or {})
            db.execute("UPDATE tasks SET status=?, data=?, updated=? WHERE id=?",
                       (status, json.dumps(data), now(), task))
            self.event(db, task, status, evidence or {})
            if status in {"failed", "publish_failed", "review_required", "verified_awaiting_review", "rejected"}:
                learning.capture(db, {**data, "id": task}, status, now())
        return self.get(task)

    def learning_proposals(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM learning_proposals ORDER BY created DESC LIMIT 100")
            return [{**dict(row), "proposal": json.loads(row["proposal"])} for row in rows]

    def decide_learning(self, proposal_id, fingerprint, status, actor, validation):
        with self.connect() as db:
            result = db.execute(
                """UPDATE learning_proposals SET status=?,actor=?,decided=?,validation=?
                   WHERE id=? AND digest=? AND status='pending'""",
                (status, actor, now(), validation, proposal_id, fingerprint),
            )
            if result.rowcount != 1:
                raise Conflict("Pending proposal or proposal digest changed.")

    def record(self, task, expected, stage, data):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM tasks WHERE id=?", (task,)).fetchone()
            if row is None or row["status"] != expected:
                raise Conflict("Run is no longer active.")
            self.event(db, task, stage, data)

    def next_job(self):
        with self.connect() as db:
            row = db.execute("""SELECT * FROM tasks
                WHERE status IN ('spec_queued','execution_queued','publish_queued','review_queued')
                ORDER BY updated LIMIT 1""").fetchone()
            return self.decode(row) if row else None

