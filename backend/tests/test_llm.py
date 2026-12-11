import httpx
import pytest

from backend.app import llm
from backend.app.schemas import Analysis


@pytest.mark.parametrize("model,thinking", [
    ("gemini-3.1-flash-lite", {}),
    ("gemini-3-flash-preview", {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}),
])
def test_gemini_native_json_request_and_usage(monkeypatch, model, thinking):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", model)
    events = []

    def post(url, *, headers, json, timeout):
        assert url == f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        assert headers == {"x-goog-api-key": "test-gemini-key"}
        assert json["generationConfig"] == {
            "maxOutputTokens": 2000, "responseMimeType": "application/json", **thinking,
        }
        assert json["contents"][0]["role"] == "user"
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "candidates": [{"content": {"parts": [
                {"thought": True, "text": "internal reasoning"},
                {"text": '{"summary":"Inventory","relevant_files":[]}'},
            ]}}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 10},
        })

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setenv("AGENTFORGE_ANALYSIS_PROVIDER", "gemini")
    router = llm.Router(lambda stage, data: events.append((stage, data)))
    assert router.generate("analysis", "Summarize", {}, Analysis)["summary"] == "Inventory"
    assert events[0][1]["output_tokens"] == 30
    assert "test-gemini-key" not in str(events)


def test_provider_fallback_records_attempts_without_credentials(monkeypatch):
    events = []
    monkeypatch.setattr(llm, "configured_providers", lambda: [
        ("gateway", "https://gateway.invalid", "gateway-key", "custom"),
        ("openai", "https://openai.invalid", "openai-key", "configured-model"),
    ])

    def request(provider, base, *_):
        if provider == "gateway":
            response = httpx.Response(401, request=httpx.Request("POST", base))
            response.raise_for_status()
        return '{"summary":"Repository summary","relevant_files":[]}', 100, 20

    router = llm.Router(lambda stage, data: events.append((stage, data)))
    monkeypatch.setattr(router, "request", request)
    result = router.generate("analysis", "Summarize", {}, Analysis)
    assert result["summary"] == "Repository summary"
    assert [event[1]["status"] for event in events if event[0] == "model_call"] == ["provider_error", "completed"]
    assert [event[1]["provider"] for event in events if event[0] == "model_fallback"] == ["openai"]
    assert "gateway-key" not in str(events) and "openai-key" not in str(events)


def test_budget_blocks_requests(monkeypatch):
    monkeypatch.setenv("MAX_RUN_TOKENS", "1")
    monkeypatch.setattr(llm, "configured_providers", lambda: [
        ("openai", "https://openai.invalid", "key", "model"),
    ])
    router = llm.Router(lambda *_: None)

    def unexpected(*_):
        pytest.fail("Model call should have been blocked by the token budget.")

    monkeypatch.setattr(router, "request", unexpected)
    with pytest.raises(llm.ModelUnavailable):
        router.generate("analysis", "Summarize", {}, Analysis)


def test_groq_request_and_measured_cost(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setenv("GROQ_MODEL", "")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("GROQ_INPUT_USD_PER_MILLION", "0.33")
    monkeypatch.setenv("GROQ_OUTPUT_USD_PER_MILLION", "0.71")
    events = []

    def post(url, *, headers, json, timeout):
        assert url == "https://api.groq.com/openai/v1/chat/completions"
        assert headers["Authorization"] == "Bearer mock-key"
        assert json["model"] == "openai/gpt-oss-120b"
        assert json["reasoning_effort"] == "low"
        assert json["response_format"] == {"type": "json_object"}
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": '{"summary":"OK","relevant_files":[]}'}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        })

    monkeypatch.setattr(llm.httpx, "post", post)
    router = llm.Router(lambda stage, data: events.append((stage, data)))
    assert router.generate("analysis", "Summarize", {}, Analysis)["summary"] == "OK"
    event = events[0][1]
    assert (event["input_tokens"], event["output_tokens"]) == (100, 20)
    assert event["estimated_cost_usd"] == pytest.approx((100 * .33 + 20 * .71) / 1e6)


@pytest.mark.parametrize(("status", "body", "kind"), [
    (429, {"details": [{"violations": [{"quotaId": "RequestsPerDay"}]}]}, "daily_quota"),
    (429, {"code": "insufficient_quota"}, "quota_exhausted"),
    (400, {"details": [{"reason": "API_KEY_INVALID"}]}, "authentication"),
    (404, {"code": "model_not_found"}, "unsupported_model"),
    (400, {"code": "tool_use_failed"}, "tool_call_failure"),
    (503, {}, "provider_outage"),
])
def test_provider_failure_classification(status, body, kind):
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"), json={"error": body})
    with pytest.raises(httpx.HTTPStatusError) as caught:
        response.raise_for_status()
    assert llm.failure_kind(caught.value, "gemini") == kind


@pytest.mark.parametrize(("daily", "expected_sleeps"), [(False, [3.0, 3.0]), (True, [])])
def test_rate_limit_retry_budget_and_fallback_opt_out(monkeypatch, daily, expected_sleeps):
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq,openai")
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    monkeypatch.setattr(llm, "configured_providers", lambda: [
        ("groq", "https://groq.invalid", "secret", "model-a"),
        ("openai", "https://openai.invalid", "secret", "model-b"),
    ])
    events, sleeps = [], []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)

    def request(provider, base, *_):
        assert provider == "groq"
        headers = {"Retry-After": "3", "x-ratelimit-remaining-requests": "0" if daily else "10"}
        httpx.Response(429, headers=headers, request=httpx.Request("POST", base)).raise_for_status()

    router = llm.Router(lambda stage, data: events.append((stage, data)))
    monkeypatch.setattr(router, "request", request)
    with pytest.raises(llm.ModelUnavailable):
        router.generate("analysis", "Summarize", {}, Analysis)
    assert sleeps == expected_sleeps
    assert sum(name == "model_call" for name, _ in events) == len(sleeps) + 1
    assert not any(stage == "model_fallback" for stage, _ in events)
    if daily:
        with pytest.raises(llm.ModelUnavailable):
            router.generate("planning", "Summarize", {}, Analysis)
        assert events[-1] == ("model_skipped", {"stage": "planning", "provider": "groq", "reason": "daily_quota"})


def test_missing_primary_does_not_fall_back_when_disabled(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq,openai")
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setattr(llm, "configured_providers", lambda: [("openai", "https://example.invalid", "key", "model")])
    events = []
    with pytest.raises(llm.ModelUnavailable):
        llm.Router(lambda stage, data: events.append((stage, data))).generate("analysis", "Summarize", {}, Analysis)
    assert events == [("model_skipped", {"stage": "analysis", "provider": "groq", "reason": "missing_configuration"})]


def test_shared_provider_gate_defers_dispatch_without_counting_a_request(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORGE_PROVIDER_GATE_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.setattr(llm, "configured_providers", lambda: [("groq", "https://example.invalid", "key", "model")])
    (tmp_path / "groq.clock").write_text(str(llm.time.time() + 60))
    events = []
    router = llm.Router(lambda stage, data: events.append((stage, data)))
    monkeypatch.setattr(router, "request", lambda *_: pytest.fail("Provider should not be called during shared cooldown"))
    with pytest.raises(llm.ModelUnavailable):
        router.generate("analysis", "Summarize", {}, Analysis)
    assert events[0][0] == "model_dispatch_deferred"
    assert not router.usage


def test_invalid_structured_response_retries_without_inventing_usage(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    monkeypatch.setenv("GROQ_INPUT_USD_PER_MILLION", "0.33")
    monkeypatch.setenv("GROQ_OUTPUT_USD_PER_MILLION", "0.71")
    monkeypatch.setattr(llm, "configured_providers", lambda: [("groq", "https://example.invalid", "key", "model")])
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    replies = iter([("not JSON", None, None), ('{"summary":"ok","relevant_files":[]}', 5, 8)])
    events = []
    router = llm.Router(lambda stage, data: events.append((stage, data)))
    monkeypatch.setattr(router, "request", lambda *_: next(replies))
    assert router.generate("analysis", "Summarize", {}, Analysis)["summary"] == "ok"
    invalid = events[0][1]
    assert invalid["failure_kind"] == "invalid_response"
    assert invalid["input_tokens"] is None and invalid["estimated_cost_usd"] is None


def test_retry_after_is_honored_or_deferred(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.setattr(llm, "configured_providers", lambda: [("groq", "https://example.invalid", "key", "model")])
    events = []
    router = llm.Router(lambda stage, data: events.append((stage, data)))

    def request(_, base, *__):
        httpx.Response(429, headers={"Retry-After": "30"}, request=httpx.Request("POST", base)).raise_for_status()

    monkeypatch.setattr(router, "request", request)
    with pytest.raises(llm.ModelUnavailable):
        router.generate("analysis", "Summarize", {}, Analysis)
    assert [stage for stage, _ in events] == ["model_call", "model_retry_deferred"]
    assert events[-1][1]["delay_seconds"] == 30

