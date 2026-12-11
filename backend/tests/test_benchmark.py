import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from backend.app.repository import digest
from backend.app.store import Store
from backend.app.workflow import apply_changes
from backend.tests.test_workflow import ScriptedRouter
from benchmarks import evaluator, run
from benchmarks.report import aggregate
from benchmarks.results import classify, sanitize


@pytest.fixture(autouse=True)
def isolate_benchmark_environment(monkeypatch):
    monkeypatch.setattr(run.os, "environ", dict(run.os.environ))


def test_versioned_paginated_task_has_matching_approval():
    task = run.load_task("pagination")
    approved = task["approval"]
    assert approved["digest"] == digest({
        "base": task["base"], "version": approved["version"], "specification": task["specification"],
    })
    assert task["repository_policy"]["files"] == ["inventory.py"]


def test_groq_profile_preserves_task_and_disables_fallback(monkeypatch):
    task = run.load_task("pagination")
    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setenv("OPENAI_API_KEY", "unused-key")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "openai,groq")
    monkeypatch.delenv("BENCHMARK_INPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("BENCHMARK_OUTPUT_USD_PER_MILLION", raising=False)
    resolved = run.resolve_model(task, "openai/gpt-oss-120b", "groq")
    for key in ("base", "approval", "ticket", "snapshot_sha256", "verification", "max_tokens", "max_estimated_cost_usd"):
        assert resolved[key] == task[key]
    run.prepare(resolved, None)
    assert [p[0] for p in run.configured_providers()] == ["groq"]


def test_missing_credentials_fails_closed(monkeypatch):
    for key in run.FALLBACK_ENV:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="Missing credentials"):
        run.prepare(run.load_task("pagination"), None)


def test_edit_scope_protects_regressions_and_benchmark_definitions():
    files = {"inventory.py": b"old", "tests/test_inventory.py": b"test", "benchmarks/tasks/pagination.json": b"task"}
    for path in ["tests/test_inventory.py", "benchmarks/tasks/pagination.json", "../inventory.py"]:
        with pytest.raises(ValueError, match="outside"):
            apply_changes(files, [{"path": path, "content": "new"}], ["inventory.py"])
    assert files["inventory.py"] == b"old"


def test_protected_evaluation_keeps_expectations_outside_sandbox(monkeypatch):
    task = run.load_task("pagination")
    cases = evaluator.load_cases(run.ROOT, task)
    roots = []

    def execute(root, command, timeout, demo):
        roots.append(root)
        assert not demo
        assert all(not (root / p).exists() for p in ["cases.json", ".git", "benchmarks"])
        output = "3 passed" if "pytest" in command else ""
        if "-c" in command and command[2] == "-c":
            assert not (root / "tests").exists()
            assert "keyboard" not in command[-1]
            assert "past_end" not in command[-1]
            output = json.dumps([{"status": c["status"], "body": c["body"]} for c in cases])
        return {"command": command, "status": "passed", "stdout": output, "stderr": "", "exit_code": 0}

    monkeypatch.setattr(evaluator, "run_command", execute)
    results = evaluator.verify_candidate({"inventory.py": b"candidate", "tests/test_inventory.py": b"regression"},
                                         task, cases, lambda: False)
    assert results[1]["test_counts"]["passed"] == 3
    assert results[-1]["test_counts"] == {"passed": 6, "failed": 0, "skipped": 0}
    assert all(not root.exists() for root in roots)


def test_protected_checks_fail_on_wrong_output(monkeypatch):
    monkeypatch.setattr(evaluator, "run_command", lambda root, command, *_: {
        "command": command, "status": "passed", "stdout": "[]", "stderr": "", "exit_code": 0,
    })
    task = run.load_task("pagination")
    checks = evaluator.verify_candidate({"inventory.py": b"candidate"}, task,
                                        evaluator.load_cases(run.ROOT, task), lambda: False)
    assert checks[-1]["status"] == "failed" and checks[-1]["test_counts"]["failed"] == 6


def test_trial_pins_snapshot_and_does_not_queue_publication(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORGE_DB", str(tmp_path / "trial.sqlite3"))
    task = run.load_task("pagination")
    task["snapshot_sha256"] = {"inventory.py": hashlib.sha256(b"baseline").hexdigest()}
    monkeypatch.setattr(run, "prepare", lambda *_: None)
    monkeypatch.setattr(run.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        stdout="sha256:" + "a" * 64, returncode=0,
    ))

    def snapshot(repo, policy, pin):
        assert (repo, policy, pin) == (task["repository"], task["repository_policy"], task["base"])
        return pin, {"inventory.py": b"baseline"}

    def process(store, row, *, load_snapshot, router, verify_candidate=None):
        assert load_snapshot(row["repository"], {}, row["base"]) == (task["base"], {"inventory.py": b"baseline"})
        with pytest.raises(ValueError, match="unpinned"):
            load_snapshot(row["repository"], {}, "future")
        if row["status"] == "spec_queued":
            store.transition(row["id"], {"spec_queued"}, "awaiting_specification",
                             {"specification": task["specification"]})
        else:
            assert row["status"] == "execution_queued" and verify_candidate
            assert row["spec_approval"]["digest"] == task["approval"]["digest"]
            store.transition(row["id"], {"execution_queued"}, "awaiting_final_approval")

    monkeypatch.setattr(run, "snapshot", snapshot)
    monkeypatch.setattr(run, "process", process)
    run.trial(task, None, "run")
    store = Store()
    row = store.listing(1, 0)[0]
    assert row["status"] == "awaiting_final_approval"
    assert store.next_job() is None


def test_timeout_exports_artifacts_and_cleans_only_trial_container(monkeypatch, tmp_path):
    commands = []

    def execute(argv, **_kwargs):
        commands.append(argv)
        if argv[0] != "docker":
            raise subprocess.TimeoutExpired(argv, 1)
        if argv[1] == "ps":
            return SimpleNamespace(stdout="a" * 12, returncode=0)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(run.subprocess, "run", execute)
    summary = run.run_once(run.load_task("pagination"), None, tmp_path, False)
    directory = tmp_path / summary["run_id"]
    assert summary["status"] == "TIMEOUT" and summary["cleanup_confirmed"]
    assert commands[-2][-1] == "label=agentforge.benchmark=" + summary["run_id"]
    assert commands[-1] == ["docker", "rm", "-f", "a" * 12]
    assert json.loads((directory / "summary.json").read_text()) == summary
    assert (directory / "test_output.log").exists()


def test_pre_dispatch_environment_error_has_explicit_non_dispatch_evidence(tmp_path):
    from benchmarks.results import export_run

    task = run.load_task("pagination")
    before = export_run(tmp_path / "before", task, None, "before", "start", 1, {}, [],
                        False, "Docker unavailable.", False, "end")
    after = export_run(tmp_path / "after", task, None, "after", "start", 1, {},
                       [{"status": "model_dispatch_enabled", "data": {}}],
                       False, "Worker lost telemetry.", False, "end")
    assert before["status"] == after["status"] == "ENVIRONMENT_ERROR"
    assert before["no_model_dispatch_confirmed"] and not after["no_model_dispatch_confirmed"]
    assert before["actual_provider_billing_usd"] is None


def test_preflight_pauses_when_docker_is_unavailable(monkeypatch):
    from benchmarks import preflight

    task = run.load_task("pagination")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.setattr(preflight, "docker", lambda args: None)
    monkeypatch.setattr(run, "restore_baseline", lambda _: pytest.fail("Docker must be checked first"))
    with pytest.raises(ValueError, match="Docker daemon"):
        preflight.check_campaign([task])


def test_benchmark_pipeline_exports_verified_mock_trial(monkeypatch, tmp_path):
    from benchmarks.results import export_run

    task = run.load_task("pagination")
    baseline = b"from fastapi import FastAPI\nITEMS = []\nresult = ITEMS[:limit]\n"
    task["snapshot_sha256"] = {"inventory.py": hashlib.sha256(baseline).hexdigest()}
    monkeypatch.setenv("AGENTFORGE_DB", str(tmp_path / "trial.sqlite3"))
    monkeypatch.setattr(run, "prepare", lambda *_: None)
    monkeypatch.setattr(run, "Router", ScriptedRouter)
    monkeypatch.setattr(run, "snapshot", lambda _, __, pin: (pin, {"inventory.py": baseline}))
    monkeypatch.setattr(run.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        stdout="sha256:" + "a" * 64, returncode=0,
    ))

    def verify(files, _task, _cases, _cancelled):
        assert b"ITEMS[offset:offset + limit]" in files["inventory.py"]
        return [{"command": command, "status": "passed", "exit_code": 0, "stdout": "", "stderr": ""}
                for command in task["verification"]]

    monkeypatch.setattr(run, "verify_candidate", verify)
    run.trial(task, None, "verified-test")
    store = Store()
    row = store.listing(1, 0)[0]
    directory = tmp_path / "result"
    result = export_run(directory, task, None, "verified-test", "start", 1, row,
                        store.events(row["id"]), False, None, True, "end")
    assert result["status"] == "SUCCESS"
    assert len(result["mandatory_approvals"]) == 1
    assert "ITEMS[offset:offset + limit]" in (directory / "generated.patch").read_text()
    assert (directory / "review.json").exists()
    assert store.next_job() is None


def test_classifications_and_unavailable_estimates(monkeypatch):
    checks = [{"status": "passed"}] * 3
    events = [{"status": "verification", "data": {"checks": checks}}]
    row = {"status": "awaiting_final_approval",
           "artifact": {"verification": checks, "diff": "+patch", "review": {"findings": []}}}
    assert classify(row, events, False, None, True) == "SUCCESS"
    assert classify({"status": "failed"}, [{"status": "model_budget", "data": {}}],
                    False, None, True) == "BUDGET_EXCEEDED"
    failed = [{"status": "verification", "data": {"checks": [{"status": "failed"}]}}]
    assert classify({"status": "failed"}, failed, False, None, True) == "FAILED"
    sample = {"duration_seconds": 2, "correction_retries": 0, "provider_retries": 0, "unplanned_human_interventions": 0,
              "provider": "gemini", "model": "model", "pipeline": "pipeline", "prompt_version": "v1"}
    summary = aggregate([{**sample, "status": "SUCCESS", "estimated_cost_usd": 0.01},
                         {**sample, "status": "FAILED", "estimated_cost_usd": None}])
    assert summary["task_success_rate"] == .5 and summary["estimated_cost_per_success"] is None
    monkeypatch.setenv("GITHUB_TOKEN", "example-sensitive-token")
    assert sanitize("contains example-sensitive-token") == "contains [redacted]"

