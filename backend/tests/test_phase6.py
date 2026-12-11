import importlib
import json
import os
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import adaptive, gateway, main, schemas, workflow
from backend.app.llm import ModelUnavailable, Router
from backend.app.repository import digest
from backend.app.store import Store


@pytest.mark.parametrize(("problem", "paths", "coverage", "expected"), [
    ("Apply offset", ["app.py"], True, "fast"),
    ("Add input validation", ["app.py"], True, "selective_review"),
    ("Apply offset", ["app.py"], False, "selective_review"),
    ("Fix an authorization rule", ["app.py"], True, "full"),
    ("Apply offset", ["app.py", "service.py"], True, "full"),
])
def test_routing(problem, paths, coverage, expected):
    decision = adaptive.decide({"problem": problem}, paths, {}, coverage, Router(None))
    assert decision.workflow == expected
    assert adaptive.Decision.model_validate_json(decision.model_dump_json()) == decision


def test_gateway_retries_and_direct_fallback(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "ai_gateway,groq")
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "true")
    monkeypatch.setenv("LLM_MAX_RETRIES", "4")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("MAX_RUN_TOKENS", "60000")
    monkeypatch.setenv("MAX_RUN_COST_USD", "1")
    monkeypatch.delenv("AI_GATEWAY_URL", raising=False)
    monkeypatch.setattr(Router, "dispatch", lambda *_: ('{"summary":"ok","relevant_files":[]}', 10, 20))
    router = Router(lambda *_: None)
    assert router.generate("analysis", "test", {}, schemas.Analysis)["summary"] == "ok"
    monkeypatch.setenv("AI_GATEWAY_URL", "http://localhost:9000")
    monkeypatch.setenv("AI_GATEWAY_TOKEN", "test-token")
    monkeypatch.setenv("AI_GATEWAY_ALLOW_UNBOUNDED_REQUEST", "true")
    calls = []

    def unavailable(*args):
        calls.append(args)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(gateway, "complete", unavailable)
    with pytest.raises(ModelUnavailable):
        router.generate("analysis", "test", {}, schemas.Analysis)
    assert len(calls) == 1 and router.usage[-1]["failure_kind"] == "network_error"
    with pytest.raises(ModelUnavailable, match="Insufficient routing budget"):
        router.generate("analysis", "test", {}, schemas.Analysis)
    assert len(calls) == 1


def test_discovered_scope_complexity_and_security():
    assert adaptive.discovered_risk("+import sqlite3\n") == "new_security_or_data_integrity_signal"
    assert adaptive.discovered_risk("+offset = 1\n") is None
    assert adaptive.discovered_risk("+line\n" * 81) == "larger_implementation"


@pytest.mark.parametrize("stale", [False, True])
def test_authenticated_checkpoint_resume(tmp_path, monkeypatch, stale):
    store = Store(tmp_path / "tasks.db")
    store.init()
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setenv("AGENTFORGE_TOKEN", "local-test-token-for-phase6")
    monkeypatch.setenv("AGENTFORGE_WORKFLOW", adaptive.ADAPTIVE)
    identity = "evaluator-a"
    monkeypatch.setattr(workflow.recovery, "evaluator", lambda: identity)
    stage_calls = []
    verifications = []
    blocked = True
    baseline = {"inventory.py": b"offset = 0\n"}
    spec = {"problem": "Fix database transaction", "relevant_files": ["inventory.py"],
            "acceptance_criteria": ["Preserve the API."]}

    def verify(*_):
        verifications.append(True)
        return [{"status": "passed", "command": ["pytest"]}]

    def generate(stage, *_):
        stage_calls.append(stage)
        if stage == "planning":
            return {"files": ["inventory.py"]}
        if stage == "coding":
            return {"summary": "fix", "edits": [{"path": "inventory.py", "content": "offset = 1\n"}]}
        if blocked:
            raise ModelUnavailable("review quota")
        return {"summary": "reviewed", "findings": []}

    monkeypatch.setattr(workflow, "verify", verify)
    snapshot = lambda *_: ("pinned", baseline)
    router = SimpleNamespace(generate=generate, usage=[], tokens=0, cost=0)
    headers = {"Authorization": "Bearer local-test-token-for-phase6"}
    with TestClient(main.api) as client:
        task = client.post("/api/tasks", headers=headers, json={
            "title": "Update inventory", "description": "Apply the approved inventory adjustment.",
        }).json()
        path = "/api/tasks/" + task["id"]
        assert client.post(path + "/execute", headers=headers).status_code == 409
        approval = digest({"base": "pinned", "version": 1, "specification": spec})
        store.transition(task["id"], {"spec_queued"}, "approved", {
            "base": "pinned", "specification": spec, "spec_version": 1, "spec_approval": {"digest": approval},
        })
        queued = client.post(path + "/execute", headers=headers).json()
        workflow.process(store, queued, load_snapshot=snapshot, router=router)
        pending = store.get(task["id"])
        assert pending["status"] == "verified_awaiting_review"
        assert client.post(path + "/resume-review").status_code == 401
        assert client.post("/api/runs/" + queued["run_id"] + "/pull-request", headers=headers).status_code == 409
        assert client.post(path + "/resume-review", headers=headers).status_code == 202
        blocked = False
        if stale:
            identity = "evaluator-b"
        workflow.process(store, store.next_job(), load_snapshot=snapshot, router=router)
        assert store.get(task["id"])["status"] == ("review_required" if stale else "awaiting_final_approval")
        assert stage_calls == ["planning", "coding", "review"] + ([] if stale else ["review"])
        assert len(verifications) == 1


def test_adaptive_escalates_once_within_approved_scope(tmp_path, monkeypatch):
    store = Store(tmp_path / "tasks.db")
    store.init()
    spec = {"problem": "Apply offset", "relevant_files": ["inventory.py"], "acceptance_criteria": ["Use offset."]}
    baseline = {"inventory.py": b"offset = 0\n"}
    task = store.create("demo", {"actor": "test"})
    task = store.transition(task["id"], {"spec_queued"}, "execution_queued", {
        "specification": spec, "spec_version": 1, "max_retries": 2, "workflow_version": adaptive.ADAPTIVE,
        "spec_approval": {"digest": digest({"base": "pinned", "version": 1, "specification": spec})},
    })
    results = iter(["failed", "failed", "passed"])
    monkeypatch.setattr(workflow, "verify", lambda *_: [{"status": next(results), "command": ["pytest"]}])
    stages = []

    def generate(stage, _, payload, __):
        stages.append(stage)
        if stage == "planning":
            return {"files": ["inventory.py", "unapproved.py"]}
        if stage == "coding":
            assert payload["scope"] == ["inventory.py"]
            return {"summary": "fix", "edits": [{"path": "inventory.py", "content": "offset = 1\n"}]}
        return {"summary": "reviewed", "findings": []}

    workflow.process(store, task, load_snapshot=lambda *_: ("pinned", baseline),
                     router=SimpleNamespace(generate=generate, usage=[]))
    assert stages == ["coding", "planning", "coding", "coding", "review"]
    assert store.get(task["id"])["status"] == "awaiting_final_approval"
    assert sum(e["status"] == "workflow_escalation" for e in store.events(task["id"])) == 1


def test_native_gateway_contract(monkeypatch, tmp_path):
    sibling = os.getenv("AGENTFORGE_GATEWAY_SOURCE")
    if not sibling:
        pytest.skip("Set AGENTFORGE_GATEWAY_SOURCE to test the real Gateway application.")
    monkeypatch.syspath_prepend(sibling)
    settings = importlib.import_module("app.config").Settings
    factory = importlib.import_module("app.main").create_app
    config = settings(_env_file=None, groq_api_key="mock-upstream", groq_model="test-model",
                      gateway_api_key="test-gateway", database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/gateway.db",
                      input_usd_per_million_tokens="1", output_usd_per_million_tokens="1")
    calls = []

    def upstream(request):
        payload = json.loads(request.content)
        assert "tools" not in payload and payload["model"] == "test-model"
        assert {message["role"] for message in payload["messages"]} == {"system", "user"}
        calls.append(payload)
        return httpx.Response(200, json={
            "model": "test-model", "choices": [{"message": {"content": '{"summary":"ok","relevant_files":[]}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        })

    with TestClient(factory(config, httpx.MockTransport(upstream)), base_url="http://localhost:9000") as client:
        monkeypatch.setattr(gateway, "httpx", SimpleNamespace(Client=lambda **_: nullcontext(client)))
        monkeypatch.setenv("LLM_PROVIDER_ORDER", "ai_gateway")
        monkeypatch.setenv("AI_GATEWAY_URL", "http://localhost:9000")
        monkeypatch.setenv("AI_GATEWAY_TOKEN", "test-gateway")
        monkeypatch.setenv("AI_GATEWAY_ALLOW_UNBOUNDED_REQUEST", "true")
        monkeypatch.setenv("AI_GATEWAY_ALLOWED_PROVIDERS", "groq")
        router = Router(lambda *_: None)
        assert router.generate("analysis", "test", {}, schemas.Analysis)["summary"] == "ok"
        assert router.usage[0]["gateway_retries"] == 0 and router.tokens == 30
        assert client.post("/v1/chat", json={"messages": []}).status_code == 401
    assert len(calls) == 1
