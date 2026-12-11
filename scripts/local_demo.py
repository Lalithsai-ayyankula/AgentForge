"""Launch the real dashboard and Docker verifier with scripted model responses."""

import argparse
import json
import os
import secrets
import tempfile
import threading
from pathlib import Path

import uvicorn
from starlette.responses import JSONResponse

from backend.app.adaptive import ADAPTIVE

SPECIFICATION = {
    "problem": "The inventory endpoint ignores offset.",
    "outcome": "Return the requested page and retain the total count.",
    "functional_requirements": ["Apply offset to the slice.", "Preserve the requested limit and response shape."],
    "nonfunctional_requirements": ["Maintain compatibility with the existing inventory API."],
    "acceptance_criteria": ["The default page contains the first two items.",
                            "Offset two returns the second page.", "An offset beyond the inventory is empty."],
    "constraints": ["Edit inventory.py only."], "relevant_files": ["inventory.py"],
    "edge_cases": ["An offset beyond the end."], "failure_scenarios": ["Repeating the first page."],
    "verification": ["Run Bandit and the protected inventory oracle."], "ambiguities": [],
    "risk": "medium", "complexity": "small",
}


def stage_portable_evidence(destination):
    """Materialize sanitized recorded summaries for an installation without raw artifacts."""
    root = Path(__file__).resolve().parents[1]
    path = root / "docs/portfolio/benchmark-evidence.json"
    archive = json.loads(path.read_bytes())
    suites = destination / "suites"
    suites.mkdir(parents=True)
    for phase, data in archive.items():
        jobs = []
        for row in data["rows"]:
            run = destination / row["run_id"]
            run.mkdir()
            (run / "summary.json").write_text(json.dumps(row), encoding="utf-8")
            jobs.append({"task": row["task"], "trial": 1, "workflow": row["workflow_version"], "run_id": row["run_id"]})
        manifest = {"suite_id": data["source_manifest_sha256"], "jobs": jobs, "approved_spec_only": phase == "phase6"}
        (suites / f"{phase}-archived.json").write_text(json.dumps(manifest), encoding="utf-8")


class DemoResponses:
    def __init__(self):
        self.usage = []

    def generate(self, stage, instructions, payload, schema):
        if stage == "coding":
            original = payload["source"]["inventory.py"]
            updated = original.replace("ITEMS[:limit]", "ITEMS[offset:offset + limit]")
            result = {"summary": "Apply the requested offset", "edits": [{"path": "inventory.py", "content": updated}]}
        else:
            result = {
                "analysis": {"summary": "Scripted demo for the inventory endpoint.", "relevant_files": ["inventory.py"]},
                "specification": SPECIFICATION,
                "review": {"summary": "Scripted review fixture. Inspect the independent Docker checks.", "findings": []},
            }[stage]
        self.record("demo_fixture_response", {"stage": stage})
        return schema.model_validate(result).model_dump()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--portable-evidence", action="store_true", help="Use bundled historical benchmark summaries.")
    args = parser.parse_args()
    token = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix="agentforge-demo-") as directory:
        root = Path(__file__).resolve().parents[1]
        if args.portable_evidence or not any((root / "benchmarks" / "results").glob("*/summary.json")):
            destination = Path(directory) / "historical-results"
            stage_portable_evidence(destination)
            os.environ["BENCHMARK_RESULTS_DIRECTORY"] = str(destination)
        os.environ.update(AGENTFORGE_DB=str(Path(directory) / "demo.sqlite3"), AGENTFORGE_TOKEN=token,
                          AGENTFORGE_WORKFLOW=ADAPTIVE, AGENTFORGE_ACTOR="demo-operator")
        from backend.app.main import api, store
        from backend.app.workflow import process

        @api.middleware("http")
        async def local_repository_only(request, call_next):
            if request.url.path.startswith("/api/auth/github/"):
                return JSONResponse({"detail": "The scripted demonstration uses the local demo repository."}, 403)
            return await call_next(request)

        store.init()
        stop = threading.Event()

        def work():
            while not stop.wait(0.2):
                task = store.next_job()
                if task:
                    process(store, task, router=DemoResponses())

        print(f"Demo dashboard at http://127.0.0.1:{args.port}/", flush=True)
        print(f"Temporary demo operator token: {token}", flush=True)
        print("Scripted model responses, real Docker verification, demo repository only.", flush=True)
        worker = threading.Thread(target=work)
        worker.start()
        try:
            uvicorn.run(api, host="127.0.0.1", port=args.port, access_log=False)
        finally:
            stop.set()
            worker.join()


if __name__ == "__main__":
    main()
