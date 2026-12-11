import logging
import os
import time

from dotenv import load_dotenv
from filelock import FileLock

from .store import Store
from .workflow import process


def recover_interrupted(store):
    for active, recovered, queued in [
        ("spec_running", "failed", "spec_queued"),
        ("executing", "failed", "execution_queued"),
        ("reviewing", "review_required", "review_queued"),
        ("publishing", "publish_queued", "publish_queued"),
    ]:
        with store.connect() as db:
            jobs = list(db.execute("SELECT id FROM tasks WHERE status=?", (active,)))
        for row in jobs:
            store.transition(row["id"], {active}, recovered,
                             {"error": "The previous worker was interrupted.", "failed_stage": queued})


def main():
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    store = Store()
    store.init()
    lock_path = os.getenv("AGENTFORGE_DB", "agentforge.sqlite3") + ".worker.lock"
    with FileLock(lock_path, timeout=0):
        recover_interrupted(store)
        while True:
            task = store.next_job()
            if task:
                process(store, task)
            else:
                time.sleep(0.75)


if __name__ == "__main__":
    main()

