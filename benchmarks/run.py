import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from filelock import FileLock
from pydantic import BaseModel, Field

from backend.app.adaptive import ADAPTIVE
from backend.app.llm import Router, configured_providers
from backend.app.repository import digest, editable, snapshot
from backend.app.reviewer import REVIEW_POLICY_VERSION, SINGLE, V1, V2, WORKFLOWS
from backend.app.schemas import Specification
from backend.app.store import Store, now
from backend.app.workflow import process

from .evaluator import load_cases, verify_candidate
from .evaluator_assets import fixture_files

ROOT = Path(__file__).resolve().parent
FALLBACK_ENV = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "LLM_API_KEY")
KEY_BY_PROVIDER = dict(zip(("openai", "anthropic", "groq", "gemini", "gateway"), FALLBACK_ENV, strict=True))
PROFILES = {("groq", "openai/gpt-oss-120b"): (0.33, 0.71)}


def workflow_profile(task, version=V1, paced=False, *, approved_spec_only=False):
    if version == V1 and not paced and not approved_spec_only:
        return task
    return {**task, "prompt_version": version, "pipeline": WORKFLOWS[version],
            "provider_pacing": paced, **({"approved_spec_only": True} if approved_spec_only else {})}


class TaskSettings(BaseModel):
    timeout_seconds: int = Field(gt=0, le=3600)
    sandbox_timeout_seconds: int = Field(gt=0, le=600)
    max_retries: int = Field(ge=0, le=3)
    max_tokens: int = Field(gt=0)
    max_estimated_cost_usd: float = Field(gt=0, allow_inf_nan=False)
    required_regression_passes: int = Field(gt=0)
    snapshot_sha256: dict[str, str] = Field(min_length=1)
    verification: list[list[str]] = Field(min_length=3, max_length=3)


def load_task(name):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,60}", name) or not (ROOT / "tasks" / f"{name}.json").is_file():
        raise ValueError("Unknown benchmark task.")
    value = json.loads((ROOT / "tasks" / f"{name}.json").read_text(encoding="utf-8"))
    origin = value.get("origin")
    length = 40 if origin == "historical" else 64
    if (value["id"] != name or origin not in {"historical", "synthetic"}
            or not re.fullmatch(rf"[0-9a-f]{{{length}}}", value["base"])
            or value.get("difficulty") not in {"easy", "medium", "hard"} or not value.get("category")):
        raise ValueError("Invalid benchmark ID, origin, difficulty, category, or immutable base.")
    parsed = Specification.model_validate(value["specification"])
    settings = TaskSettings.model_validate(value)
    if any(not re.fullmatch(r"[0-9a-f]{64}", sha) for sha in settings.snapshot_sha256.values()):
        raise ValueError("Benchmark snapshot requires a SHA-256 for every file.")
    if settings.verification[-1] != ["protected_http_oracle"]:
        raise ValueError("Benchmark definition is missing its trusted oracle.")
    if parsed.ambiguities:
        raise ValueError("The benchmark specification has unresolved ambiguities.")
    approval = value["approval"]
    expected = digest({"base": value["base"], "version": approval["version"], "specification": parsed.model_dump()})
    if not approval["actor"] or not approval["at"] or expected != approval["digest"]:
        raise ValueError("The recorded approval does not bind this pinned specification.")
    scope = value["repository_policy"]["files"]
    if not scope or not all(editable(path) for path in scope) or set(parsed.relevant_files) != set(scope):
        raise ValueError("Approved source scope does not match the benchmark policy.")
    if origin == "synthetic" and (
        value["repository"] != f"fixture/{name}" or value.get("app_module") != "app"
        or digest(value["snapshot_sha256"]) != value["base"]
    ):
        raise ValueError("Synthetic baseline identity or manifest does not match its definition.")
    load_cases(ROOT, value)
    return value


def list_tasks(category=None, difficulty=None):
    tasks = [load_task(path.stem) for path in (ROOT / "tasks").glob("*.json")]
    return [task for task in sorted(tasks, key=lambda item: (item["id"] != "pagination", item["id"]))
            if (not category or task["category"] == category) and (not difficulty or task["difficulty"] == difficulty)]


def restore_baseline(task):
    if task.get("origin") == "synthetic":
        files = fixture_files(ROOT, task)
        hashes = {path: hashlib.sha256(content).hexdigest() for path, content in files.items()}
        return digest(hashes), files
    return snapshot(task["repository"], task["repository_policy"], task["base"])


def prepare(task, model):
    provider = task["model"]["provider"]
    model = model or task["model"]["name"]
    for key in FALLBACK_ENV:
        if key != KEY_BY_PROVIDER[provider]:
            os.environ.pop(key, None)
    for key in list(os.environ):
        if key.startswith("AGENTFORGE_") and key.endswith(("_MODEL", "_PROVIDER")):
            del os.environ[key]
    os.environ.update({
        f"{provider.upper()}_MODEL" if provider != "gateway" else "LLM_MODEL": model,
        "MAX_RUN_TOKENS": str(task["max_tokens"]),
        "MAX_RUN_COST_USD": str(task["max_estimated_cost_usd"]),
        "SANDBOX_TIMEOUT_SECONDS": str(task["sandbox_timeout_seconds"]),
        "SANDBOX_MEMORY_LIMIT": "1g", "SANDBOX_CPU_LIMIT": "1",
        "LLM_PROVIDER_ORDER": provider, "LLM_FALLBACK_ENABLED": "false",
        "LLM_MAX_RETRIES": "2",
    })
    for kind in ("INPUT", "OUTPUT"):
        key = f"{provider.upper()}_{kind}_USD_PER_MILLION"
        os.environ[key] = str(task[f"{kind.lower()}_usd_per_million"])
        os.environ.pop(f"LLM_{kind}_USD_PER_MILLION", None)
    if not configured_providers():
        raise ValueError(f"Missing credentials for benchmark provider {provider}.")


def resolve_model(task, model, provider=None):
    provider = provider or task["model"]["provider"]
    if not model and provider == "groq":
        model = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
    model = model or (task["model"]["name"] if provider == task["model"]["provider"] else
                      os.getenv("LLM_MODEL" if provider == "gateway" else f"{provider.upper()}_MODEL"))
    if not model:
        raise ValueError("Specify a model for the selected benchmark provider.")
    if {"provider": provider, "name": model} == task["model"]:
        return task
    profile = PROFILES.get((provider, model))
    rates = {}
    for index, kind in enumerate(("input", "output")):
        key = f"BENCHMARK_{kind.upper()}_USD_PER_MILLION"
        try:
            rate = float(os.environ.get(key) or (profile[index] if profile else ""))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"A model override requires a numeric {key}.") from exc
        if not math.isfinite(rate) or rate < 0:
            raise ValueError(f"{key} must be finite and nonnegative.")
        rates[f"{kind}_usd_per_million"] = rate
    return {**task, **rates, "model": {"provider": provider, "name": model}}


def trial(task, model, run_id):
    store = Store()
    store.init()
    prepare(task, model)
    image = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", task["sandbox_image"]],
                           capture_output=True, timeout=15, check=False, text=True)
    image_id = image.stdout.strip()
    if image.returncode or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError("Docker benchmark image is unavailable.")
    os.environ["SANDBOX_IMAGE"] = image_id
    cases = load_cases(ROOT, task)
    store.register(task["repository"], task["repository_policy"])
    created = store.create(task["repository"], {
        **task["ticket"], "actor": "benchmark-runner", "base": task["base"], "sandbox_image_id": image_id,
        "max_retries": task["max_retries"], "run_id": run_id,
        "workflow_version": task["prompt_version"],
        "reviewer_policy": REVIEW_POLICY_VERSION if task["prompt_version"] in {V2, ADAPTIVE} else None,
        "workflow_source_sha256": {
            path: hashlib.sha256((ROOT.parent / path).read_bytes()).hexdigest()
            for path in ("backend/app/llm.py", "backend/app/workflow.py", "backend/app/reviewer.py")
        },
    })
    task_id = created["id"]
    pinned, files = restore_baseline(task)
    if pinned != task["base"]:
        raise ValueError("Restored snapshot differs from the pinned commit.")
    hashes = {path: hashlib.sha256(content).hexdigest() for path, content in sorted(files.items())}
    if hashes != task["snapshot_sha256"]:
        raise ValueError("Restored files differ from the benchmark snapshot manifest.")
    store.record(task_id, "spec_queued", "snapshot_restored", {
        "base": pinned, "files": hashes,
    })

    def restore(_repo, _policy, pin):
        if pin != pinned:
            raise ValueError("Workflow requested an unpinned snapshot.")
        return pinned, files.copy()

    def evaluate(candidate, cancelled):
        return verify_candidate(candidate, task, cases, cancelled)

    router = Router(None)
    store.record(task_id, "spec_queued", "model_dispatch_enabled", {})
    if task["prompt_version"] != SINGLE and not task.get("approved_spec_only"):
        process(store, created, load_snapshot=restore, router=router)
    else:
        store.transition(task_id, {"spec_queued"}, "awaiting_specification",
                         evidence={"source": "approved_benchmark_specification"})
    current = store.get(task_id)
    if current["status"] != "awaiting_specification":
        return
    approval = task["approval"]
    current = store.transition(task_id, {"awaiting_specification"}, "execution_queued", {
        "generated_specification": current.get("specification"),
        "specification": task["specification"], "spec_version": approval["version"],
        "spec_digest": approval["digest"], "spec_approval": approval,
    }, {"approval_mode": "synthetic_fixture_policy" if task["origin"] == "synthetic"
        else "historical_exact_specification", **approval}, current["updated"])
    process(store, current, load_snapshot=restore, verify_candidate=evaluate, router=router)


def child(name, model, run_id, mode, provider, workflow, paced, *, approved_spec_only=False):
    database = os.environ["AGENTFORGE_DB"]
    load_dotenv(override=True)
    os.environ["AGENTFORGE_DB"] = database
    if mode == "trial":
        lease = Path(os.environ["AGENTFORGE_TRIAL_LEASE"])
        with FileLock(str(lease) + ".lock", timeout=0):
            if lease.exists():
                raise ValueError("Interrupted worker was retired before dispatch.")
            task = workflow_profile(resolve_model(load_task(name), model, provider), workflow, paced,
                                    approved_spec_only=approved_spec_only)
            trial(task, model, run_id)
    else:
        store = Store()
        process(store, store.next_job())


def cleanup(run_id):
    try:
        result = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=agentforge.benchmark={run_id}"],
                                capture_output=True, text=True, timeout=10, check=False)
        ids = result.stdout.split()
        if result.returncode or any(not re.fullmatch(r"[0-9a-f]{12,64}", item) for item in ids):
            return False
        if ids:
            removed = subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=15, check=False)
            return removed.returncode == 0
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


def trial_lease(destination, run_id):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Invalid trial identifier.")
    lease = (destination / "worker-leases" / run_id).resolve()
    lease.parent.mkdir(parents=True, exist_ok=True)
    return lease


def run_once(task, model, destination, publish, *, run_id=None, timeout=None):
    from .results import export_run

    run_id = run_id or uuid.uuid4().hex
    started_at = now()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="agentforge-benchmark-") as temp:
        db_path = str(Path(temp) / "trial.sqlite3")
        env = {**os.environ, "AGENTFORGE_DB": db_path, "AGENTFORGE_BENCHMARK_RUN": run_id,
               "TEMP": temp, "TMP": temp, "TMPDIR": temp,
               "AGENTFORGE_TRIAL_LEASE": str(trial_lease(destination, run_id))}
        env.pop("AGENTFORGE_PROVIDER_GATE_DIR", None)
        argv = [sys.executable, "-m", "benchmarks.run", "--task", task["id"], "--_child", run_id,
                "--provider", task["model"]["provider"], "--model", task["model"]["name"],
                "--workflow", task["prompt_version"]]
        if task.get("approved_spec_only"):
            argv.append("--_approved-spec-only")
        if task.get("provider_pacing"):
            argv.append("--paced")
            env["AGENTFORGE_PROVIDER_GATE_DIR"] = str((destination / "provider-gates").resolve())
        error, timed_out = None, False
        try:
            response = subprocess.run(argv, env=env, timeout=timeout or task["timeout_seconds"], text=True,
                                      capture_output=True, check=False)
            if response.returncode:
                error = response.stdout.strip() or "Benchmark worker failed."
        except subprocess.TimeoutExpired:
            timed_out = True
            error = "Benchmark exceeded its wall-clock timeout."
        except OSError:
            error = "Benchmark worker process could not be started."
        clean = cleanup(run_id)
        def collect():
            store = Store(db_path)
            store.init()
            tasks = store.listing(1, 0)
            row = tasks[0] if tasks else {}
            events = store.events(row["id"]) if row else []
            summary = export_run(destination / run_id, task, model, run_id, started_at, round(time.monotonic() - started, 3),
                                 row, events, timed_out, error, clean, now())
            if publish and summary["status"] == "SUCCESS" and sys.stdin.isatty():
                fingerprint = row["artifact_digest"]
                print(f"Review {destination / run_id / 'generated.patch'} before publishing.")
                if input(f"Enter artifact digest {fingerprint} to approve and publish: ").strip() == fingerprint:
                    approval = {"actor": os.getenv("AGENTFORGE_ACTOR", "local-operator"),
                                "at": now(), "digest": fingerprint}
                    store.transition(row["id"], {"awaiting_final_approval"}, "publish_queued",
                                     {"final_approval": approval}, approval)
                    subprocess.run([*argv, "--_publish"], env=env, timeout=90, check=False)
                    row = store.get(row["id"])
                    (destination / run_id / "publication.json").write_text(json.dumps({
                        "status": row["status"], "approval": approval, "pull_request": row.get("pull_request"),
                        "error": row.get("error"),
                    }, indent=2), encoding="utf-8")
            return summary
        return collect()


def main():
    parser = argparse.ArgumentParser(description="Run an AgentForge benchmark task or suite.")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--task")
    selection.add_argument("--suite", choices=["all"])
    selection.add_argument("--resume", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--workflow", choices=WORKFLOWS, default=V1)
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--compare", action="store_true", help="Interleave the three Phase 5 strategies.")
    comparison.add_argument("--compare-adaptive", action="store_true", help="Compare single, V2, and adaptive with one fixed model.")
    parser.add_argument("--tasks", help="Choose specific IDs for a suite (comma-separated).")
    parser.add_argument("--paced", action="store_true", help="Coordinate provider dispatch between workers.")
    parser.add_argument("--provider", choices=KEY_BY_PROVIDER)
    parser.add_argument("--repeat", type=int, default=1, choices=range(1, 21), metavar="1-20")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--category")
    parser.add_argument("--difficulty", choices=["easy", "medium", "hard"])
    parser.add_argument("--concurrency", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--suite-manifest", type=Path)
    parser.add_argument("--prioritize", help="Comma-separated task IDs to schedule first in each repetition.")
    parser.add_argument("--max-suite-cost", type=float)
    parser.add_argument("--max-suite-seconds", type=float)
    parser.add_argument("--cooldown", type=float, default=2)
    parser.add_argument("--pilot-task", help="Run only this task's profiles before pausing the full campaign.")
    parser.add_argument("--recover-run", action="append", default=[],
                        help="Retry a terminal failed run as a separate recovery trial on resume.")
    parser.add_argument("--recover-interrupted", action="store_true",
                        help="Recover an interrupted slot after confirming its previous worker has exited.")
    parser.add_argument("--publish-draft", action="store_true")
    parser.add_argument("--_child", help=argparse.SUPPRESS)
    parser.add_argument("--_publish", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--_approved-spec-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args._child:
        try:
            child(args.task, args.model, args._child, "publish" if args._publish else "trial", args.provider,
                  args.workflow, args.paced, approved_spec_only=args._approved_spec_only)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            print(str(exc) if type(exc) is ValueError else f"Benchmark infrastructure error ({type(exc).__name__}).")
            return 1
        return 0
    if args.publish_draft and (args.task != "pagination" or args.workflow != V1
                               or args.repeat != 1 or not sys.stdin.isatty()):
        parser.error("--publish-draft requires an interactive single historical pagination run.")
    load_dotenv(override=True)
    if not args.task:
        from .suite import manifest_path, schedule

        if any(value is not None and (not math.isfinite(value) or value < 0)
               for value in (args.max_suite_cost, args.max_suite_seconds, args.cooldown)):
            parser.error("Suite limits must be finite and nonnegative.")
        try:
            saved = json.loads(args.resume.read_text(encoding="utf-8")) if args.resume else None
            names = saved["order"] if saved else [task["id"] for task in list_tasks(args.category, args.difficulty)]
            if args.tasks and not saved:
                selected = list(dict.fromkeys(name.strip() for name in args.tasks.split(",")))
                if any(name not in names for name in selected):
                    raise ValueError("A requested task is outside the selected suite.")
                names = selected
            if args.prioritize and not args.resume:
                priority = list(dict.fromkeys(name.strip() for name in args.prioritize.split(",")))
                if any(name not in names for name in priority):
                    raise ValueError("A prioritized task is outside the selected suite.")
                names = priority + [name for name in names if name not in priority]
            tasks = []
            for index, name in enumerate(names):
                task_name, _, saved_version = name.partition("@")
                task = resolve_model(load_task(task_name), args.model, args.provider or "groq")
                order = [SINGLE, V2, ADAPTIVE] if args.compare_adaptive else [SINGLE, V1, V2]
                cycle = index % len(order)
                versions = order[cycle:] + order[:cycle] if (args.compare or args.compare_adaptive) and not saved else [saved_version or args.workflow]
                tasks.extend(workflow_profile(task, version, args.paced or args.compare or args.compare_adaptive or bool(
                    saved and saved.get("provider_pacing")
                ), approved_spec_only=args.compare_adaptive or bool(saved and saved.get("approved_spec_only")))
                             for version in versions)
            if not tasks:
                raise ValueError("No benchmark tasks match the selection.")
            path = args.resume or args.suite_manifest or manifest_path(args.results)
            max_cost = args.max_suite_cost if args.resume or args.max_suite_cost is not None else 30
            max_seconds = args.max_suite_seconds if args.resume or args.max_suite_seconds is not None else 3600
            manifest = schedule(tasks, args.results, path, repeat=args.repeat,
                                concurrency=args.concurrency, max_cost=max_cost,
                                max_seconds=max_seconds, cooldown=args.cooldown, resume=bool(args.resume),
                                pilot=args.pilot_task, recovery_runs=args.recover_run,
                                recover_interrupted=args.recover_interrupted)
            print(f"Suite {manifest['status']}: {path}")
            if manifest.get("stop_reason"):
                print(f"Stop reason: {manifest['stop_reason']}")
            print(f"Scheduled this invocation: {manifest['scheduled_this_invocation']}")
            print(json.dumps(manifest["budget"]))
            return 0 if all(job["status"] == "SUCCESS" for job in manifest["jobs"]) else 1
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    try:
        task = workflow_profile(resolve_model(load_task(args.task), args.model, args.provider), args.workflow, args.paced, approved_spec_only=args._approved_spec_only)
    except ValueError as exc:
        parser.error(str(exc))
    statuses = []
    for _ in range(args.repeat):
        result = run_once(task, args.model, args.results, args.publish_draft)
        statuses.append(result["status"])
        print(f"{result['run_id']} {result['status']} ({result['duration_seconds']:.2f}s)")
        if result.get("failure_kind") in {"daily_quota", "quota_exhausted"}:
            break
    return 0 if all(status == "SUCCESS" for status in statuses) else 1


if __name__ == "__main__":
    sys.exit(main())

