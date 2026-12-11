import asyncio
import importlib
import json
import os
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import gateway, schemas
from backend.app.llm import Router


@pytest.fixture
def strict_gateway(monkeypatch, tmp_path):
    sibling = os.getenv("AGENTFORGE_GATEWAY_SOURCE")
    if not sibling:
        pytest.skip("Local sibling Gateway checkout required.")
    monkeypatch.syspath_prepend(sibling)
    settings = importlib.import_module("app.config").Settings
    factory = importlib.import_module("app.main").create_app
    config = settings(_env_file=None, groq_api_key="fixture-key", groq_model="openai/gpt-oss-120b",
                      groq_base_url="https://api.groq.com/openai/v1", gateway_api_key="fixture-gateway",
                      database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/strict.db",
                      input_usd_per_million_tokens="1", output_usd_per_million_tokens="2",
                      provider_max_retries=3, retry_base_seconds=0.003, log_prompts=False)
    payload = {"messages": [{"role": "user", "content": "Return a JSON object"}], "budget": {
        "max_output_tokens": 40, "max_input_tokens": 400, "remaining_tokens": 5000,
        "max_estimated_cost_usd": "0.1", "remaining_estimated_cost_usd": "0.1",
        "allowed_providers": ["groq"], "allowed_models": ["openai/gpt-oss-120b"],
        "timeout_seconds": 1, "max_retries": 1,
    }}
    headers = {"Authorization": "Bearer fixture-gateway"}
    return factory, config, payload, headers


@pytest.mark.parametrize(("case", "status", "count"), [
    ("ok", 200, 1), ("retry", 200, 2), ("retry_exhausted", 422, 2),
    ("cost", 422, 0), ("tokens", 422, 0), ("wrong_model", 422, 0),
    ("unknown_usage", 502, 1), ("timeout", 504, 1),
])
def test_strict_gateway_contract(strict_gateway, case, status, count):
    factory, config, payload, headers = strict_gateway
    calls = []
    usage = {"prompt_tokens": 18, "completion_tokens": 5, "total_tokens": 23}
    if case == "cost":
        payload["budget"]["remaining_estimated_cost_usd"] = "0.00000001"
    if case == "tokens":
        payload["budget"]["max_input_tokens"] = 1
    if case == "wrong_model":
        payload["budget"]["allowed_models"] = ["model-not-approved"]
    if case == "timeout":
        payload["budget"]["timeout_seconds"] = 0.05

    async def upstream(request):
        body = json.loads(request.content)
        assert body["max_completion_tokens"] == 40
        assert body["model"] == "openai/gpt-oss-120b"
        calls.append(body)
        if case == "timeout":
            await asyncio.sleep(0.2)
        if case == "retry_exhausted" or (case == "retry" and len(calls) == 1):
            return httpx.Response(503, json={"error": {"code": "temporary"}})
        return httpx.Response(200, json={
            "model": body["model"], "choices": [{"message": {"content": '{"summary":"ok","relevant_files":[]}'}}],
            **({"usage": usage} if case != "unknown_usage" else {}),
        })

    with TestClient(factory(config, httpx.MockTransport(upstream))) as client:
        assert client.get("/v1/console/request-budget").status_code == 401
        assert client.get("/v1/console/request-budget", headers=headers).json() == {"version": 1}
        response = client.post("/v1/chat", json=payload, headers=headers)
    assert response.status_code == status
    assert len(calls) == count
    if status == 422:
        assert response.json()["error"] == "request_budget_rejected"
    if status == 200:
        assert response.json()["budget"]["attempts"] == count
        assert response.json()["budget"]["reserved_tokens"] > response.json()["usage"]["total_tokens"]
        assert response.json()["cost_estimate_complete"] is (case == "ok")


def test_agentforge_consumes_gateway_receipt(monkeypatch, strict_gateway):
    factory, config, _, _ = strict_gateway

    def upstream(request):
        body = json.loads(request.content)
        assert body["max_completion_tokens"] == 2000
        assert "mock-sensitive-token" not in request.content.decode()
        return httpx.Response(200, json={
            "model": body["model"], "choices": [{"message": {"content": '{"summary":"ok","relevant_files":[]}'}}],
            "usage": {"prompt_tokens": 18, "completion_tokens": 5, "total_tokens": 23},
        })

    with TestClient(factory(config, httpx.MockTransport(upstream)), base_url="http://localhost:9000") as client:
        monkeypatch.setattr(gateway, "httpx", SimpleNamespace(Client=lambda **_: nullcontext(client)))
        for name, value in {
            "AI_GATEWAY_URL": "http://localhost:9000", "AI_GATEWAY_TOKEN": "fixture-gateway",
            "AI_GATEWAY_ALLOWED_PROVIDERS": "groq", "AI_GATEWAY_ALLOWED_MODELS": "openai/gpt-oss-120b",
            "AI_GATEWAY_REQUIRE_REQUEST_BUDGET": "true", "LLM_PROVIDER_ORDER": "ai_gateway",
            "GITHUB_TOKEN": "mock-sensitive-token", "MAX_RUN_TOKENS": "60000", "MAX_RUN_COST_USD": "1",
        }.items():
            monkeypatch.setenv(name, value)
        router = Router(lambda *_: None)
        assert router.generate("analysis", "Return JSON.", {"text": "mock-sensitive-token"}, schemas.Analysis)
        assert router.tokens == router.usage[0]["budget_reserved_tokens"]
        assert router.cost == router.usage[0]["budget_reserved_estimated_usd"]
