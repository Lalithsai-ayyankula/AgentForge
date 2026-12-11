import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from .evaluator_assets import validate_task
from .run import ROOT, list_tasks, restore_baseline


def check(task):
    try:
        pin, files = restore_baseline(task)
        if pin != task["base"]:
            raise ValueError("Validation baseline hash mismatch.")
        return validate_task(ROOT, task, files)
    except (OSError, ValueError) as exc:
        return {"task": task["id"], "passed": False, "reason": str(exc)}


def main():
    parser = argparse.ArgumentParser(description="Validate pinned benchmark evaluators without model calls.")
    parser.add_argument("--task")
    parser.add_argument("--concurrency", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "evaluator-validation.json")
    args = parser.parse_args()
    load_dotenv(override=True)
    tasks = [task for task in list_tasks() if not args.task or task["id"] == args.task]
    if not tasks:
        parser.error("No matching tasks.")
    with ThreadPoolExecutor(args.concurrency) as pool:
        results = list(pool.map(check, tasks))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for item in results:
        print(item["task"], "PASS" if item["passed"] else "FAIL", flush=True)
    return 0 if all(item["passed"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

