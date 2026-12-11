import asyncio
import hmac
import json
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .llm import configured_providers
from .repository import GitHub, digest, editable
from .schemas import Approval, RepositoryInput, Revision, TicketInput
from .store import Conflict, Store, now

load_dotenv()
store = Store()


@asynccontextmanager
async def lifespan(_):
    store.init()
    yield


def operator(authorization: str = Header(default="")):
    token = os.getenv("AGENTFORGE_TOKEN", "")
    if len(token) < 24:
        raise HTTPException(503, "Configure AGENTFORGE_TOKEN with at least 24 characters.")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})
    return os.getenv("AGENTFORGE_ACTOR", "local-operator")


api = FastAPI(title="AgentForge", version="0.1.0", lifespan=lifespan)
auth = Depends(operator)


@api.exception_handler(Conflict)
async def conflict_handler(_, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=409, content={"detail": str(exc)})


def task_or_404(task_id):
    try:
        return store.get(task_id)
    except KeyError as exc:
        raise HTTPException(404, "Task not found.") from exc


def policy_or_404(repo):
    try:
        return store.repository(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not found.") from exc


def github_error(exc):
    return HTTPException(502, str(exc) if type(exc) is ValueError else "GitHub request failed.")


@api.get("/health")
def health():
    return {"status": "ok"}


@api.get("/ready")
def ready():
    try:
        with store.connect() as db:
            db.execute("SELECT id FROM tasks LIMIT 1").fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(503, "Database unavailable.") from exc
    gateway_ready = (bool(os.getenv("AI_GATEWAY_URL") and os.getenv("AI_GATEWAY_TOKEN"))
                     and (os.getenv("AI_GATEWAY_ALLOW_UNBOUNDED_REQUEST", "").lower() == "true"
                          or (os.getenv("AI_GATEWAY_REQUIRE_REQUEST_BUDGET", "").lower() == "true"
                              and bool(os.getenv("AI_GATEWAY_ALLOWED_MODELS"))))
                     and bool(os.getenv("AI_GATEWAY_ALLOWED_PROVIDERS"))
                     and "ai_gateway" in (os.getenv("LLM_PROVIDER_ORDER") or "").split(","))
    if len(os.getenv("AGENTFORGE_TOKEN", "")) < 24 or not (configured_providers() or gateway_ready):
        raise HTTPException(503, "Operator token or model provider is unconfigured.")
    return {"status": "ready", "checks": ["database", "configuration"]}


@api.post("/api/auth/github/connect", status_code=201, dependencies=[auth])
def connect(payload: RepositoryInput):
    if not all(map(editable, payload.files)):
        raise HTTPException(422, "Editable paths must name permitted Python source files.")
    try:
        repo = GitHub(payload.name).call("GET")
        canonical = repo["full_name"]
        policy = {"branch": repo["default_branch"], "files": sorted(set(payload.files)),
                  "url": repo["html_url"]}
        store.register(canonical, policy)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Repository already registered.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise github_error(exc) from exc
    return {"id": canonical, **policy}


@api.get("/api/repositories", dependencies=[auth])
def repositories():
    return store.repositories()


@api.get("/api/repositories/{repo:path}/issues", dependencies=[auth])
def issues(repo: str, page: int = Query(1, ge=1)):
    policy_or_404(repo)
    if repo == "demo":
        return [{"number": 1, "title": "Apply offset when listing inventory",
                 "body": "GET /items ignores offset. Preserve the default page and total count, and return an empty page past the last item."}]
    try:
        results = GitHub(repo).call("GET", "/issues", params={"page": page, "per_page": 30})
    except (httpx.HTTPError, ValueError) as exc:
        raise github_error(exc) from exc
    return [{key: issue.get(key) for key in ("number", "title", "body", "html_url")}
            for issue in results if "pull_request" not in issue]


@api.post("/api/tasks", status_code=201)
def create(payload: TicketInput, actor: str = auth):
    from .reviewer import V1, WORKFLOWS

    policy_or_404(payload.repository)
    workflow_version = os.getenv("AGENTFORGE_WORKFLOW", V1)
    if workflow_version not in WORKFLOWS:
        raise HTTPException(503, "Configure a supported AgentForge workflow.")
    return store.create(payload.repository, {**payload.model_dump(exclude={"repository"}), "actor": actor,
                                             "created": now(), "workflow_version": workflow_version})


@api.get("/api/tasks", dependencies=[auth])
def tasks(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
    return store.listing(limit, offset)


@api.get("/api/tasks/{task_id}", dependencies=[auth])
def task_detail(task_id: str):
    return task_or_404(task_id)


@api.get("/api/tasks/{task_id}/specification", dependencies=[auth])
def specification(task_id: str):
    task = task_or_404(task_id)
    if not task.get("specification"):
        raise HTTPException(404, "Specification is pending.")
    return {key: task.get(key) for key in ("specification", "spec_digest", "spec_version", "spec_approval", "base")}


@api.post("/api/tasks/{task_id}/specification/approve")
def approve_spec(task_id: str, payload: Approval, actor: str = auth):
    task = task_or_404(task_id)
    if payload.digest != task.get("spec_digest") or payload.digest != digest({
        "base": task.get("base"), "version": task.get("spec_version"), "specification": task.get("specification"),
    }):
        raise Conflict("Specification digest has changed.")
    if task["specification"]["ambiguities"]:
        raise Conflict("Resolve specification ambiguities before approval.")
    approval = {"actor": actor, "at": now(), "digest": payload.digest, "version": task["spec_version"]}
    return store.transition(task_id, {"awaiting_specification"}, "approved", {"spec_approval": approval},
                            approval, task["updated"])


@api.post("/api/tasks/{task_id}/specification/reject")
def reject_spec(task_id: str, actor: str = auth):
    task_or_404(task_id)
    return store.transition(task_id, {"awaiting_specification", "approved"}, "rejected",
                            {"spec_approval": None}, {"actor": actor})


@api.post("/api/tasks/{task_id}/specification/revise")
def revise(task_id: str, payload: Revision, actor: str = auth):
    task = task_or_404(task_id)
    allowed = {"awaiting_specification", "approved"}
    evidence = {"actor": actor, "feedback": payload.feedback}
    changes = {"revision_feedback": payload.feedback, "spec_approval": None}
    if payload.specification is None:
        if not payload.feedback.strip():
            raise HTTPException(422, "Provide revision feedback or a revised specification.")
        return store.transition(task_id, allowed, "spec_queued", changes, evidence, task["updated"])
    if task["status"] not in allowed:
        raise Conflict("Task cannot be revised in its current state.")
    spec = payload.specification.model_dump()
    version = task["spec_version"] + 1
    value = digest({"base": task["base"], "version": version, "specification": spec})
    changes.update(specification=spec, spec_version=version, spec_digest=value)
    return store.transition(task_id, allowed, "awaiting_specification", changes,
                            {**evidence, "version": version, "digest": value, "specification": spec}, task["updated"])


@api.post("/api/tasks/{task_id}/execute", status_code=202)
def execute(task_id: str, actor: str = auth):
    task_or_404(task_id)
    run = uuid.uuid4().hex
    return store.transition(task_id, {"approved"}, "execution_queued",
                            {"run_id": run, "run_started_at": now()}, {"actor": actor, "run_id": run})


@api.post("/api/tasks/{task_id}/resume-review", status_code=202)
def resume_review(task_id: str, actor: str = auth):
    task = task_or_404(task_id)
    return store.transition(task_id, {"verified_awaiting_review"}, "review_queued",
                            {"error": None}, {"actor": actor}, task["updated"])


@api.post("/api/tasks/{task_id}/cancel")
def cancel(task_id: str, actor: str = auth):
    task_or_404(task_id)
    return store.transition(task_id, {"spec_queued", "spec_running", "awaiting_specification",
                            "approved", "execution_queued", "executing", "awaiting_final_approval", "publish_queued",
                            "verified_awaiting_review", "review_queued", "reviewing"},
                            "cancelled", evidence={"actor": actor})


@api.post("/api/tasks/{task_id}/retry", status_code=202)
def retry(task_id: str, actor: str = auth):
    task = task_or_404(task_id)
    stage = task.get("failed_stage")
    desired = {"spec_queued": "spec_queued", "execution_queued": "approved", "publish_queued": "publish_queued"}.get(stage)
    if not desired:
        raise Conflict("Task has no retryable failure.")
    return store.transition(task_id, {"failed", "publish_failed"}, desired,
                            {"error": None}, {"actor": actor}, task["updated"])


def run_task(run_id):
    with store.connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE json_extract(data,'$.run_id')=?", (run_id,)).fetchone()
        if row is None:
            archived = db.execute("SELECT snapshot FROM archived_runs WHERE id=?", (run_id,)).fetchone()
            if archived is None:
                raise HTTPException(404, "Run not found.")
            return json.loads(archived["snapshot"])
        return store.decode(row)


@api.get("/api/runs/{run_id}", dependencies=[auth])
def run_detail(run_id: str):
    return run_task(run_id)


@api.get("/api/runs/{run_id}/logs", dependencies=[auth])
def logs(run_id: str):
    task = run_task(run_id)
    return store.events(task["id"])


@api.get("/api/tasks/{task_id}/events", dependencies=[auth])
async def events(task_id: str, request: Request, last_event_id: int = Header(0)):
    task_or_404(task_id)

    async def stream():
        cursor = last_event_id
        while not await request.is_disconnected():
            for event in await asyncio.to_thread(store.events, task_id, cursor):
                cursor = event["seq"]
                yield f"id: {cursor}\ndata: {json.dumps(event)}\n\n"
            yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@api.get("/api/runs/{run_id}/events", dependencies=[auth])
async def run_events(run_id: str, request: Request, last_event_id: int = Header(0)):
    return await events(run_task(run_id)["id"], request, last_event_id)


def artifact_field(run_id, name):
    task = run_task(run_id)
    if "artifact" not in task:
        raise HTTPException(404, "Verified evidence is pending.")
    return task["artifact"] if name == "evidence" else task["artifact"][name]


@api.get("/api/runs/{run_id}/diff", dependencies=[auth])
def diff(run_id: str):
    return artifact_field(run_id, "diff")


@api.get("/api/runs/{run_id}/verification", dependencies=[auth])
def verification(run_id: str):
    return artifact_field(run_id, "verification")


@api.get("/api/runs/{run_id}/review", dependencies=[auth])
def review(run_id: str):
    return artifact_field(run_id, "review")


@api.get("/api/runs/{run_id}/evidence", dependencies=[auth])
def evidence(run_id: str):
    return artifact_field(run_id, "evidence")


@api.post("/api/runs/{run_id}/approve")
def approve_final(run_id: str, payload: Approval, actor: str = auth):
    task = run_task(run_id)
    if task_or_404(task["id"])["run_id"] != run_id:
        raise Conflict("This run has been superseded.")
    if payload.digest != task.get("artifact_digest") or payload.digest != digest(task.get("artifact")):
        raise Conflict("Artifact digest has changed.")
    approval = {"actor": actor, "at": now(), "digest": payload.digest}
    return store.transition(task["id"], {"awaiting_final_approval"}, "verified",
                            {"final_approval": approval}, approval, task["updated"])


@api.post("/api/runs/{run_id}/pull-request", status_code=202)
def publish(run_id: str, actor: str = auth):
    task = run_task(run_id)
    if task_or_404(task["id"])["run_id"] != run_id:
        raise Conflict("This run has been superseded.")
    if task["repository"] == "demo":
        raise Conflict("Demo produces local evidence and has no GitHub destination.")
    if task["status"] in {"publish_queued", "publishing", "published"}:
        return task
    if digest(task.get("artifact")) != (task.get("final_approval") or {}).get("digest"):
        raise Conflict("Artifact approval is missing or stale.")
    return store.transition(task["id"], {"verified", "publish_failed"}, "publish_queued",
                            evidence={"actor": actor}, version=task["updated"])


@api.get("/api/runs/{run_id}/pull-request", dependencies=[auth])
def pull_status(run_id: str):
    task = run_task(run_id)
    if not task.get("pull_request"):
        raise HTTPException(404, "Draft pull request has not been created.")
    try:
        client = GitHub(task["repository"])
        return client.pr_info(client.call("GET", f"/pulls/{task['pull_request']['number']}"))
    except (httpx.HTTPError, ValueError) as exc:
        raise github_error(exc) from exc


class LearningDecision(BaseModel):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    validation: str = Field(default="", max_length=2000)


@api.get("/api/analytics/security", dependencies=[auth])
def security_evidence():
    with store.connect() as db:
        events = {row[0]: row[1] for row in db.execute(
            """SELECT status,count(*) FROM events
               WHERE status IN ('scope_violation','security_violation','checkpoint_recovery',
                                'verified_awaiting_review') GROUP BY status"""
        )}
        sandbox_failures = db.execute(
            """SELECT count(*) FROM events e, json_each(e.data, '$.checks') c
               WHERE e.status='verification'
                 AND json_extract(c.value,'$.status') IN ('environment_error','timed_out')"""
        ).fetchone()[0]
        budget_seen = db.execute(
            "SELECT 1 FROM events WHERE status='model_call' AND json_extract(data,'$.budget_contract')=1 LIMIT 1"
        ).fetchone() is not None
    evidence_path = benchmark_results_directory() / "phase7-security-validation.json"
    try:
        validation = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        validation = {}
    return {"events": events, "sandbox_failures": sandbox_failures, "validation": validation,
            "gateway_configured": bool(os.getenv("AI_GATEWAY_URL") and os.getenv("AI_GATEWAY_TOKEN")),
            "gateway_strict_required": os.getenv("AI_GATEWAY_REQUIRE_REQUEST_BUDGET", "").lower() == "true",
            "gateway_request_cap_supported": budget_seen, "learning_proposals": store.learning_proposals()}


@api.post("/api/learning/{proposal_id}/{decision}")
def decide_learning(proposal_id: str, decision: str, payload: LearningDecision, actor: str = auth):
    if decision not in {"approve", "reject"}:
        raise HTTPException(422, "Choose approve or reject.")
    validation = payload.validation.strip()
    if decision == "approve" and not validation:
        raise HTTPException(422, "Record the regression validation evidence before approving.")
    from .secrets import redact

    status = "approved" if decision == "approve" else "rejected"
    store.decide_learning(proposal_id, payload.digest, status, actor, redact(validation))
    return {"status": status, "version": payload.digest}


@api.get("/api/analytics/overview", dependencies=[auth])
def overview():
    with store.connect() as db:
        summary = {row[0]: row[1] for row in db.execute("SELECT status, count(*) FROM tasks GROUP BY status")}
        row = db.execute("""SELECT avg(json_extract(data,'$.artifact.duration_seconds')),
            count(json_extract(data,'$.artifact_digest')) FROM tasks""").fetchone()
    return {"total": sum(summary.values()), "verified_artifacts": row[1],
            "failed": summary.get("failed", 0) + summary.get("publish_failed", 0),
            "pending_approvals": summary.get("awaiting_specification", 0) + summary.get("awaiting_final_approval", 0),
            "published": summary.get("published", 0), "average_execution_seconds": row[0], "statuses": summary}


@api.get("/api/analytics/models", dependencies=[auth])
def models():
    with store.connect() as db:
        rows = db.execute("SELECT data FROM events WHERE status='model_call' ORDER BY seq DESC LIMIT 250")
        return [json.loads(row["data"]) for row in rows]


@api.get("/api/analytics/costs", dependencies=[auth])
def costs():
    with store.connect() as db:
        row = db.execute("""SELECT sum(json_extract(data, '$.estimated_cost_usd')),
            count(json_extract(data, '$.estimated_cost_usd')), count(*),
            sum(json_extract(data, '$.partial_estimated_cost_usd')),
            count(json_extract(data, '$.partial_estimated_cost_usd'))
            FROM events WHERE status='model_call'""").fetchone()
    return {"estimated_usd": row[0], "priced_calls": row[1], "total_model_calls": row[2],
            "partial_estimated_usd": row[3], "partially_priced_calls": row[4]}


def benchmark_results_directory():
    from benchmarks.run import ROOT

    return Path(os.getenv("BENCHMARK_RESULTS_DIRECTORY") or ROOT / "results").resolve()


@api.get("/api/benchmarks/results", dependencies=[auth])
def benchmark_results(task: str | None = None, provider: str | None = None, model: str | None = None,
                      difficulty: str | None = None, workflow: str | None = None, status: str | None = None,
                      strategy: str | None = None, origin: str | None = None, suite: str | None = None):
    from benchmarks.report import matched_strategies, read_runs, report
    from benchmarks.run import list_tasks

    directory = benchmark_results_directory()
    all_runs = read_runs(directory)
    suite_directory = directory / "suites"
    suites = {path.stem: path for path in suite_directory.glob("*.json")
              if path.is_file() and not path.is_symlink()}
    manifest = None
    if suite:
        if suite not in suites:
            raise HTTPException(404, "Benchmark suite not found.")
        manifest = json.loads(suites[suite].read_text(encoding="utf-8"))
        run_ids = {job["run_id"] for job in manifest["jobs"]}
        all_runs = [row for row in all_runs if row["run_id"] in run_ids]
    definitions = list_tasks()
    fields = {"task": task, "provider": provider, "model": model, "difficulty": difficulty,
              "prompt_version": workflow, "status": status, "pipeline": strategy, "origin": origin}
    matches = [row for row in all_runs if all(not value or row.get(key) == value for key, value in fields.items())]
    options = {key: sorted({row[key] for row in all_runs if row.get(key)}) for key in fields}
    options["task"] = sorted(task["id"] for task in definitions)
    options["suite"] = sorted(suites)
    comparison = matched_strategies([manifest], matches) if manifest else None
    return {**report(matches), "task_count": len(definitions), "options": options, "comparison": comparison}


@api.get("/api/benchmarks/results/{run_id}", dependencies=[auth])
def benchmark_artifacts(run_id: str):
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise HTTPException(404, "Benchmark run not found.")
    root = benchmark_results_directory()
    directory = root / run_id
    if directory.resolve().parent != root or not (directory / "summary.json").is_file():
        raise HTTPException(404, "Benchmark run not found.")
    results = {}
    for key, name in {"patch": "generated.patch", "verification": "verification.json",
                      "review": "review.json", "metadata": "metadata.json", "checkpoints": "checkpoints.json"}.items():
        path = directory / name
        if path.is_file() and path.resolve().parent == directory.resolve() and path.stat().st_size <= 2_000_000:
            raw = path.read_text(encoding="utf-8")
            results[key] = json.loads(raw) if name.endswith(".json") else raw
    return results


frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend.is_dir():
    api.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @api.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(frontend / "index.html")

