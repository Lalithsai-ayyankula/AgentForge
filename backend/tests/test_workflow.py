import pytest
from fastapi.testclient import TestClient

from backend.app import main, workflow
from backend.app.repository import editable
from backend.app.store import Store

TOKEN = "test-operator-token-with-24-characters"
SPEC = {
    "problem": "Offset ignored", "outcome": "Offset applied", "functional_requirements": ["Apply offset"],
    "nonfunctional_requirements": [], "acceptance_criteria": ["Second page works"], "constraints": [],
    "relevant_files": ["inventory.py"], "edge_cases": [], "failure_scenarios": [],
    "verification": ["Protected inventory checks"], "ambiguities": [], "risk": "low", "complexity": "small",
}


class ScriptedRouter:
    def __init__(self, record):
        self.usage = []

    def generate(self, stage, instructions, payload, schema):
        outputs = {
            "analysis": {"summary": "Inventory", "relevant_files": ["inventory.py"]},
            "specification": SPEC,
            "planning": {"files": ["inventory.py"], "steps": ["Fix slice"], "dependencies": [],
                         "testing_strategy": "Protected checks", "regressions": [], "security_implications": [],
                         "scope_boundaries": ["inventory.py"]},
            "review": {"summary": "Looks correct", "findings": []},
            "failure_analysis": {"cause": "Test failed", "steps": ["Inspect slice"],
                                 "regression_suggestion": "Offset beyond end"},
        }
        if stage == "coding":
            outputs[stage] = {"summary": "Apply offset", "edits": [{
                "path": "inventory.py", "content": payload["source"]["inventory.py"].replace(
                    "ITEMS[:limit]", "ITEMS[offset:offset + limit]"),
            }]}
        return schema.model_validate(outputs[stage]).model_dump()


@pytest.fixture
def system(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORGE_DB", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("AGENTFORGE_TOKEN", TOKEN)
    monkeypatch.setattr(workflow, "Router", ScriptedRouter)
    with TestClient(main.api) as client:
        client.headers.update({"Authorization": f"Bearer {TOKEN}"})
        yield client, Store()


def create(client, **kwargs):
    response = client.post("/api/tasks", json={"title": "Inventory pagination",
                           "description": "Respect offset when listing inventory.", **kwargs})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def advance(store):
    queued = store.next_job()
    assert queued is not None
    workflow.process(store, queued)
    return store.get(queued["id"])


def approve(client, task, spec):
    response = client.post(f"/api/tasks/{task}/specification/approve", json={"digest": spec["spec_digest"]})
    assert response.status_code == 200, response.text


def test_approval_and_retry_to_verified_artifact(system, monkeypatch):
    client, store = system
    checks = iter(["failed", "passed"])
    monkeypatch.setattr(workflow, "verify", lambda *args: [{"status": next(checks)}])
    task = create(client)
    assert client.post(f"/api/tasks/{task}/execute").status_code == 409
    approve(client, task, advance(store))
    response = client.post(f"/api/tasks/{task}/execute")
    assert response.status_code == 202
    run = response.json()["run_id"]
    assert client.post(f"/api/tasks/{task}/execute").status_code == 409
    final = advance(store)
    assert final["status"] == "awaiting_final_approval"
    assert final["artifact"]["attempts"] == 2
    assert "ITEMS[offset:offset + limit]" in client.get(f"/api/runs/{run}/diff").json()
    assert client.post(f"/api/runs/{run}/approve", json={"digest": "0" * 64}).status_code == 409
    response = client.post(f"/api/runs/{run}/approve", json={"digest": final["artifact_digest"]})
    assert response.json()["status"] == "verified"
    assert client.post(f"/api/runs/{run}/pull-request").status_code == 409


def test_revision_and_rejection(system):
    client, store = system
    task = create(client)
    spec = advance(store)
    approve(client, task, spec)
    revised = client.post(f"/api/tasks/{task}/specification/revise", json={
        "specification": {**SPEC, "outcome": "Preserve total count and apply the offset"},
    }).json()
    assert revised["spec_approval"] is None
    assert revised["spec_digest"] != spec["spec_digest"]
    assert client.post(f"/api/tasks/{task}/execute").status_code == 409
    assert client.post(f"/api/tasks/{task}/specification/reject").json()["status"] == "rejected"


def test_maximum_retry_and_cancel(system, monkeypatch):
    client, store = system
    monkeypatch.setattr(workflow, "verify", lambda *args: [{"status": "failed"}])
    task = create(client, max_retries=0)
    approve(client, task, advance(store))
    client.post(f"/api/tasks/{task}/execute")
    assert advance(store)["status"] == "failed"
    assert client.post(f"/api/tasks/{task}/retry").json()["status"] == "approved"
    assert client.post(f"/api/tasks/{task}/cancel").json()["status"] == "cancelled"
    assert store.next_job() is None


@pytest.mark.parametrize("path", ["../inventory.py", "tests/item.py", "pkg/test_item.py",
                                  "pkg/sitecustomize.py", "a/.git/config.py", "app/file.py:secret"])
def test_protected_paths(path):
    assert not editable(path)

