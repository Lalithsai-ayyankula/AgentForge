import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from filelock import FileLock

from backend.app import main
from backend.app.reviewer import SINGLE, V1, V2, WORKFLOWS
from benchmarks import run
from benchmarks.evaluator import load_cases, validate_responses
from benchmarks.report import matched_strategies, report
from benchmarks.suite import budget, completed, new_manifest, schedule, write_state


@pytest.fixture(autouse=True)
def local_preflight(monkeypatch):
    monkeypatch.setattr("benchmarks.preflight.check_campaign", lambda tasks: {t["id"]: "passed" for t in tasks})


def test_inventory_and_independent_baselines():
    tasks = run.list_tasks()
    assert len(tasks) == 10
    assert tasks[0]["id"] == "pagination"
    assert len({task["base"] for task in tasks}) == 10
    assert sum(task["origin"] == "historical" for task in tasks) == 1
    assert len(run.list_tasks(difficulty="hard")) == 2
    assert [t["id"] for t in run.list_tasks(category="transaction-consistency")] == ["atomic-transfer"]
    for task in tasks[1:]:
        pin, files = run.restore_baseline(task)
        assert pin == task["base"]
        assert "test_regression.py" in files
        assert not any("reference" in path or "cases.json" in path for path in files)


def test_generic_oracle_requires_status_payload_and_all_requests():
    task = run.load_task("duplicate-subscriber")
    cases = load_cases(run.ROOT, task)
    correct = [[step["expect"] for step in case["steps"]] for case in cases]
    cases_passed, shape = validate_responses(cases, correct, True)
    assert shape and all(item["passed"] for item in cases_passed)
    invalid = deepcopy(correct)
    invalid[0][1]["status"] = 201
    assert not validate_responses(cases, invalid, True)[0][0]["passed"]
    assert not validate_responses(cases, invalid[:1], True)[1]


def test_suite_runs_repetition_and_never_publishes(monkeypatch, tmp_path):
    calls = []

    def fake(task, _model, _destination, publish, *, run_id, timeout):
        assert not publish and timeout > 0
        calls.append((task["id"], run_id))
        return {"status": "SUCCESS", "run_id": run_id, "estimated_cost_usd": .001}

    monkeypatch.setattr(run, "run_once", fake)
    tasks = run.list_tasks(difficulty="hard")
    state = schedule(tasks, tmp_path, tmp_path / "suite.json", repeat=2, concurrency=2,
                     max_cost=5, max_seconds=60, cooldown=0)
    assert state["status"] == "COMPLETE"
    assert sorted(task for task, _ in calls) == ["cart-discount"] * 2 + ["indexed-lookup"] * 2
    assert len({key for _, key in calls}) == 4


@pytest.mark.parametrize(("budget", "failure_kind", "reason", "attempted"), [
    (5, "daily_quota", "provider_quota", 1),
    (0.1, None, "global_estimated_cost_budget", 0),
])
def test_suite_marks_remaining_jobs_not_executed(monkeypatch, tmp_path, budget, failure_kind, reason, attempted):
    monkeypatch.setattr(run, "run_once", lambda *_, run_id, **__: {
        "status": "FAILED", "run_id": run_id, "failure_kind": failure_kind, "estimated_cost_usd": None,
    })
    state = schedule(run.list_tasks(difficulty="easy"), tmp_path, tmp_path / "suite.json",
                     repeat=1, concurrency=1, max_cost=budget, max_seconds=60, cooldown=0)
    assert state["status"] == "PARTIAL"
    assert state["stop_reason"] == reason
    assert sum(j["status"] == "FAILED" for j in state["jobs"]) == attempted
    assert all(j["failure_reason"] == reason for j in state["jobs"] if j["status"] == "NOT_EXECUTED")


def test_resume_recovers_finished_run_and_cleans_interrupted_run(monkeypatch, tmp_path):
    tasks = run.list_tasks(difficulty="hard")
    path = tmp_path / "suite.json"
    manifest = new_manifest(tasks, 1, 5, 60)
    manifest["jobs"][0].update(status="RUNNING", run_id="a" * 32)
    manifest["jobs"][1].update(status="RUNNING", run_id="b" * 32)
    artifact = tmp_path / ("a" * 32)
    artifact.mkdir()
    (artifact / "summary.json").write_text(json.dumps({
        "status": "SUCCESS", "run_id": "a" * 32, "estimated_cost_usd": 0.01,
    }))
    write_state(path, manifest)
    cleaned = []
    monkeypatch.setattr(run, "cleanup", lambda key: not cleaned.append(key))
    monkeypatch.setattr(run, "run_once", lambda *_, run_id, **__: {
        "status": "SUCCESS", "run_id": run_id, "estimated_cost_usd": 0.02,
    })
    final = schedule(tasks, tmp_path, path, repeat=1, concurrency=1, max_cost=None, max_seconds=None,
                     cooldown=0, resume=True, recover_interrupted=True)
    assert cleaned == ["b" * 32]
    assert final["jobs"][0]["run_id"] == "a" * 32
    assert final["jobs"][1]["run_id"] != "b" * 32
    assert final["jobs"][1]["interrupted_run_ids"] == ["b" * 32]


@pytest.mark.parametrize(("result", "expected_known", "expected_unknown"), [
    ({"status": "ENVIRONMENT_ERROR", "requests": 0, "no_model_dispatch_confirmed": True}, None, 0),
    ({"status": "ENVIRONMENT_ERROR", "requests": 0}, None, 1),
    ({"status": "SUCCESS", "estimated_cost_usd": .03}, .03, 0),
    ({"status": "FAILED", "requests": 2, "known_call_estimated_cost_usd": .05}, .05, .95),
    ({"status": "FAILED", "requests": 1}, None, 1),
])
def test_budget_uses_evidence_and_preserves_unknown_costs(result, expected_known, expected_unknown):
    manifest = new_manifest([run.load_task("pagination")], 1, 2, 60)
    job = manifest["jobs"][0]
    job.update(status="RUNNING", active_reservation_usd=1)
    assert budget(manifest)["available_usd"] == 1
    completed(job, {"run_id": "a", **result}, 1)
    assert job["costs"]["known_estimated_usd"] == expected_known
    assert job["costs"]["unknown_reserved_usd"] == pytest.approx(expected_unknown)
    assert budget(manifest)["actual_billing_usd"] is None
    assert budget(manifest)["available_usd"] == pytest.approx(2 - (expected_known or 0) - expected_unknown)


def test_infrastructure_pause_and_explicit_recovery_preserve_terminal_outcomes(monkeypatch, tmp_path):
    task = run.load_task("pagination")
    manifest = tmp_path / "suite.json"
    calls = []

    def unavailable(_):
        raise ValueError("Docker daemon is unavailable.")

    def invoke(*_, run_id, **__):
        calls.append(run_id)
        return {"status": "FAILED" if len(calls) == 1 else "SUCCESS", "run_id": run_id}

    monkeypatch.setattr(run, "run_once", invoke)
    monkeypatch.setattr("benchmarks.preflight.check_campaign", unavailable)
    options = {"repeat": 1, "concurrency": 1, "max_seconds": 60, "cooldown": 0, "max_cost": 1}
    paused = schedule([task], tmp_path, manifest, **options)
    assert paused["status"] == "PAUSED" and paused["scheduled_this_invocation"] == 0
    monkeypatch.setattr("benchmarks.preflight.check_campaign", lambda _: {})
    initial = schedule([task], tmp_path, manifest, resume=True, **options)
    original = initial["jobs"][0]
    started = schedule([task], tmp_path, manifest, resume=True, recovery_runs=[original["run_id"]], **options)
    assert started["stop_reason"] == "global_estimated_cost_budget"
    assert started["scheduled_this_invocation"] == 0
    final = schedule([task], tmp_path, manifest, resume=True, recovery_runs=[original["run_id"]],
                     **{**options, "max_cost": 2})
    assert final["jobs"][0] == original
    assert len(final["jobs"]) == len(calls) == 2
    assert final["jobs"][1]["recovery_of"] == original["run_id"]


def test_pilot_requires_explicit_budget_and_recovery_will_not_duplicate_live_worker(monkeypatch, tmp_path):
    tasks = run.list_tasks(difficulty="hard")
    path = tmp_path / "suite.json"
    pilot = tasks[0]["id"]
    opts = {"repeat": 1, "concurrency": 1, "max_seconds": 60, "cooldown": 0, "max_cost": 2}
    monkeypatch.setattr(run, "run_once", lambda *_, run_id, **__: {
        "status": "SUCCESS", "run_id": run_id, "estimated_cost_usd": .01,
    })
    paused = schedule(tasks, tmp_path, path, pilot=pilot, **opts)
    assert paused["stop_reason"] == "pilot_budget_approval_required"
    with pytest.raises(ValueError, match="requires explicit"):
        schedule(tasks, tmp_path, path, resume=True, **{**opts, "max_cost": None})
    run_id = "e" * 32
    paused["jobs"][1].update(status="RUNNING", run_id=run_id, active_reservation_usd=1)
    write_state(path, paused)
    with FileLock(str(run.trial_lease(tmp_path, run_id)) + ".lock", timeout=0):
        result = schedule(tasks, tmp_path, path, resume=True, recover_interrupted=True, **opts)
    assert result["stop_reason"] == "interrupted_worker_still_active"
    assert result["scheduled_this_invocation"] == 0


def trial(task, status, cost, **kwargs):
    return {
        "task": task, "provider": "groq", "model": "model", "pipeline": "pipeline", "prompt_version": "v1",
        "origin": "synthetic", "category": "validation", "difficulty": "easy", "duration_seconds": 3,
        "estimated_cost_usd": cost, "correction_retries": 0, "provider_retries": 0,
        "unplanned_human_interventions": 0, "status": status, **kwargs,
    }


def test_aggregation_keeps_provider_failures_in_end_to_end_denominator():
    rows = [trial("one", "SUCCESS", .01, reached_coding=True),
            trial("one", "SUCCESS", .02, reached_coding=True),
            trial("two", "FAILED", None, failure_kind="daily_quota")]
    result = report(rows)
    totals = result["aggregate"]
    assert totals["distinct_tasks_solved"] == 1 and totals["successful"] == 2
    assert totals["task_success_rate"] == 2 / 3 and totals["coding_success_rate"] == 1
    assert totals["provider_blocked_runs"] == 1 and totals["pricing_coverage"] == 2 / 3
    assert totals["estimated_cost_per_distinct_solved_task"] is None
    assert result["groups"]["difficulty"]["easy"]["runs"] == 3


def test_matched_comparison_excludes_historical_and_retains_live_failures():
    profiles = [run.workflow_profile(run.load_task("pagination"), version, paced=True)
                for version in (SINGLE, V1, V2)]
    suite = new_manifest(profiles, 1, 10, 60)
    rows = []
    for number, job in enumerate(suite["jobs"], 1):
        job["run_id"] = str(number)
        version = job["workflow"]
        row = trial("pagination", "FAILED" if version == V2 else "SUCCESS", None,
                    run_id=job["run_id"], base="fixed", experiment_source_sha256="same-code",
                    functional_success=True, reached_coding=True)
        rows.append({**row, "prompt_version": version, "pipeline": WORKFLOWS[version]})
    partial = matched_strategies([suite], rows[:-1])
    assert partial["planned_cells"] == 1 and partial["matched_cells"] == []
    result = matched_strategies([suite], rows)
    assert len(result["matched_cells"]) == 1
    enhanced = result["groups"]["context-aware-multi-stage"]
    assert enhanced["task_success_rate"] == 0 and enhanced["functional_success_rate"] == 1
    baseline = result["groups"]["single-agent"]
    assert baseline["task_success_rate"] == 1


def test_benchmark_api_serves_saved_evidence_and_filters(monkeypatch, tmp_path):
    token = "test-operator-token-long-enough"
    monkeypatch.setenv("AGENTFORGE_TOKEN", token)
    monkeypatch.setenv("AGENTFORGE_DB", str(tmp_path / "api.sqlite3"))
    monkeypatch.setenv("BENCHMARK_RESULTS_DIRECTORY", str(tmp_path))
    run_id = "c" * 32
    directory = tmp_path / run_id
    directory.mkdir()
    (directory / "summary.json").write_text(json.dumps(trial("quantity-validation", "SUCCESS", .01, run_id=run_id)))
    (directory / "generated.patch").write_text("+fixed\n")
    with TestClient(main.api, headers={"Authorization": "Bearer " + token}) as client:
        response = client.get("/api/benchmarks/results?difficulty=easy")
        assert response.status_code == 200
        assert response.json()["task_count"] == 10
        assert response.json()["aggregate"]["successful"] == 1
        assert client.get("/api/benchmarks/results?difficulty=hard").json()["runs"] == []
        assert client.get("/api/benchmarks/results/" + run_id).json()["patch"] == "+fixed\n"
        assert client.get("/api/benchmarks/results/not-a-run").status_code == 404

