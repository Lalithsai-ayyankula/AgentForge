import json

import pytest

from backend.app import reviewer, workflow
from backend.app.repository import digest
from backend.app.store import Store
from benchmarks.results import classify


def finding(**overrides):
    return {
        "id": "model-id", "severity": "high", "category": "functional", "claim": "missing_import",
        "symbol": "sqlite3", "path": "app.py", "start_line": 3, "end_line": 3,
        "explanation": "The import is missing.", "evidence": "return sqlite3.connect(database)",
        "acceptance_criterion": None, "expected": "The endpoint works.", "observed": "A NameError.",
        "confidence": "high", "fix": "Import sqlite3.", "independently_verifiable": True,
        **overrides,
    }


SOURCE = {"app.py": b'import sqlite3\ndef execute(database):\n    return sqlite3.connect(database)\n'}
OTHER = finding(claim="other", symbol=None, explanation="Potential transaction issue.")


def assess(item, before=SOURCE, after=SOURCE, criteria=()):
    result = reviewer.assess_review({"summary": "", "findings": [item]}, before, after, ["app.py"], criteria)
    return result["findings"][0]["validation"]


def test_existing_import_and_existing_pydantic_default_contradict_findings():
    assert assess(finding()) == "CONTRADICTED"
    baseline = {"app.py": b'class Cart(BaseModel):\n    code: str = ""\n'}
    item = finding(claim="default_changed", symbol="Cart.code", start_line=2, end_line=2, evidence='code: str = ""')
    assert assess(item, baseline, baseline) == "CONTRADICTED"


def test_genuine_removed_import_and_changed_default_are_confirmed():
    modified = {"app.py": b'\ndef execute(database):\n    return sqlite3.connect(database)\n'}
    assert assess(finding(), SOURCE, modified) == "CONFIRMED"
    baseline = {"app.py": b'def list_items(limit=2):\n    return limit\n'}
    changed = {"app.py": b'def list_items(limit=10):\n    return limit\n'}
    criterion = "Preserve the default limit."
    item = finding(claim="default_changed", symbol="list_items.limit", start_line=1, end_line=1,
                   evidence="def list_items(limit=10):", acceptance_criterion=criterion)
    assert assess(item, baseline, changed, [criterion]) == "CONFIRMED"


def test_genuine_new_dynamic_execution_requires_correction():
    before = {"app.py": b'@app.get("/")\ndef read(value: str):\n    return value\n'}
    after = {"app.py": b'@app.get("/")\ndef read(value: str):\n    return eval(value)\n'}
    item = finding(category="security", claim="unsafe_execution", symbol="eval", evidence="return eval(value)")
    assert assess(item, before, after) == "CONFIRMED"


def test_incorrect_claim_about_a_passed_check_is_contradicted():
    item = finding(claim="verification_failed", symbol="pytest")
    result = reviewer.assess_review({"summary": "", "findings": [item]}, SOURCE, SOURCE, ["app.py"], [],
                                  [{"check": "pytest", "status": "passed"}])
    assert result["findings"][0]["validation"] == "CONTRADICTED"


@pytest.mark.parametrize("item", [finding(path="unknown.py"), finding(start_line=999, end_line=999),
                                  finding(evidence="return not_present()"), OTHER])
def test_invalid_anchors_and_unproven_transaction_concerns_remain_unverified(item):
    assert assess(item) == "UNVERIFIED"


def test_source_context_includes_import_defaults_and_excludes_hidden_files():
    before = {"app.py": b'import os\n\ndef cart(code=""):\n    return code\n',
              "caller.py": b'def invoke():\n    return cart()\n',
              "tests/oracle.py": b'never_send_expected_results'}
    after = {**before, "app.py": before["app.py"].replace(b"return code", b"return code.upper()")}
    result = reviewer.source_context(before, after, ["app.py", "caller.py"])
    assert sorted(result) == ["app.py", "caller.py"]
    assert "import os" in str(result) and 'code=""' in str(result)
    assert "never_send" not in str(result)


def test_context_caps_file_count_and_source_budget():
    before = {f"module_{index}.py": b"def example():\n    return 0\n" for index in range(10)}
    after = {path: b"def example():\n    return 1\n" + b"# padding\n" * 1000 for path in before}
    result = reviewer.source_context(before, after, list(before))
    assert len(result) <= reviewer.MAX_FILES
    assert sum(len(row["text"].encode()) + 12 for lines in result.values() for row in lines) <= reviewer.SOURCE_BYTES


def run_workflow(monkeypatch, tmp_path, findings, codes, results, *, version=reviewer.V2, retries=1):
    baseline = {"app.py": b'import sqlite3\n\ndef execute(database):\n    return sqlite3.connect(database)\n'}
    spec = {"relevant_files": ["app.py"], "acceptance_criteria": ["Preserve existing behavior."]}
    store = Store(tmp_path / "review.sqlite3")
    store.init()
    store.register("fixture/example", {"files": ["app.py"]})
    t = store.create("fixture/example", {"actor": "test-operator"})
    fingerprint = digest({"base": "base", "version": 1, "specification": spec})
    t = store.transition(t["id"], {"spec_queued"}, "execution_queued", {
        "base": "base", "specification": spec, "spec_version": 1, "spec_approval": {"digest": fingerprint},
        "max_retries": retries, "workflow_version": version,
    })
    stages = []

    class Router:
        def __init__(self):
            self.usage = []

        def generate(self, stage, _prompt, payload, schema):
            stages.append((stage, payload))
            if stage == "planning":
                return {"files": ["app.py"]}
            if stage == "coding":
                return {"summary": "Candidate", "edits": [{"path": "app.py", "content": next(codes)}]}
            assert schema is reviewer.GroundedReview
            result = next(findings)
            if isinstance(result, Exception):
                raise result
            return {"summary": "Review", "findings": result}

    def verifier(_files, _cancelled):
        status = next(results)
        return [{"status": status, "command": [command], "exit_code": int(status != "passed")}
                for command in ("bandit", "pytest", "oracle")]

    workflow.process(store, t, router=Router(), load_snapshot=lambda *_: ("base", baseline), verify_candidate=verifier)
    return store.get(t["id"]), store.events(t["id"]), stages


def test_contradicted_high_claim_never_triggers_correction(monkeypatch, tmp_path):
    code = 'import sqlite3\ndef execute(database):\n    return sqlite3.connect(database)\n'
    row, trace, stages = run_workflow(monkeypatch, tmp_path, iter([[finding()]]), iter([code]), iter(["passed"]))
    assert row["status"] == "awaiting_final_approval"
    assert row["artifact"]["review"]["findings"][0]["validation"] == "CONTRADICTED"
    assert sum(stage == "coding" for stage, _ in stages) == 1
    assert classify(row, trace, False, None, True) == "SUCCESS"


def test_unproven_high_risk_escalates_even_when_checks_pass(monkeypatch, tmp_path):
    code = 'import sqlite3\ndef execute(database):\n    return sqlite3.connect(database)\n'
    row, _, stages = run_workflow(monkeypatch, tmp_path, iter([[OTHER]]), iter([code]), iter(["passed"]))
    assert row["status"] == "review_required" and "artifact" not in row
    assert row["verified_checkpoint"]["review"]["findings"][0]["validation"] == "UNVERIFIED"
    assert sum(stage == "coding" for stage, _ in stages) == 1


def test_regressive_correction_keeps_checkpoint_without_auto_approval(monkeypatch, tmp_path):
    first = '\ndef execute(database):\n    return sqlite3.connect(database)\n'
    second = 'import sqlite3\ndef renamed(database):\n    return sqlite3.connect(database)\n'
    row, events, stages = run_workflow(monkeypatch, tmp_path, iter([[finding()]]),
                                      iter([first, second]), iter(["passed", "failed"]))
    assert row["status"] == "review_required" and "artifact" not in row
    assert row["verified_checkpoint"]["edits"][0]["content"] == first
    assert any(e["status"] == "correction_regression" for e in events)
    assert "confirmed" in json.dumps([payload for stage, payload in stages if stage == "coding"][1]).lower()


def test_single_strategy_uses_same_verifier_without_reviewer(monkeypatch, tmp_path):
    code = 'import sqlite3\ndef execute(database):\n    return sqlite3.connect(database)\n'
    row, events, stages = run_workflow(monkeypatch, tmp_path, iter([]), iter([code]), iter(["passed"]),
                                      version=reviewer.SINGLE)
    assert [stage for stage, _ in stages] == ["coding"]
    assert row["artifact"]["review"] is None and classify(row, events, False, None, True) == "SUCCESS"


def test_review_provider_failure_retains_verified_candidate(monkeypatch, tmp_path):
    code = 'import sqlite3\ndef execute(database):\n    return sqlite3.connect(database)\n'
    row, events, _ = run_workflow(monkeypatch, tmp_path, iter([workflow.ModelUnavailable("Reviewer unavailable.")]),
                                  iter([code]), iter(["passed"]))
    assert row["status"] == "failed" and "artifact" not in row
    assert row["verified_checkpoint"]["edits"][0]["content"] == code
    assert row["verified_checkpoint"]["review"] is None
    assert [event["status"] for event in events][-3:] == ["verified_checkpoint", "review_context", "failed"]


def test_repeated_confirmed_claim_escalates_without_another_correction(monkeypatch, tmp_path):
    code = '\ndef execute(database):\n    return sqlite3.connect(database)\n'
    row, trace, stages = run_workflow(monkeypatch, tmp_path, iter([[finding()], [finding()]]),
                                      iter([code, code]), iter(["passed", "passed"]), retries=3)
    assert row["status"] == "review_required"
    assert sum(stage == "coding" for stage, _ in stages) == 2
    assert sum(e["status"] == "correction_trigger" for e in trace) == 1


def test_next_repair_starts_from_restored_checkpoint(monkeypatch, tmp_path):
    first = '\ndef execute(database):\n    return sqlite3.connect(database)\n'
    regression = 'def wrong_endpoint():\n    return None\n'
    fixed = 'import sqlite3\n\ndef execute(database):\n    return sqlite3.connect(database)  # restored binding\n'
    row, trace, stages = run_workflow(monkeypatch, tmp_path, iter([[finding()], []]),
                                      iter([first, regression, fixed]), iter(["passed", "failed", "passed"]), retries=2)
    assert row["status"] == "awaiting_final_approval"
    assert any(e["status"] == "correction_regression" and e["data"]["restored_for_retry"] for e in trace)
    coding = [payload for stage, payload in stages if stage == "coding"]
    assert coding[2]["source"]["app.py"] == first

