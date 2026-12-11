import math
import os
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field


class Usage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class BudgetReceipt(BaseModel):
    attempts: int = Field(ge=1, strict=True)
    reserved_tokens: int = Field(gt=0, strict=True)
    reserved_estimated_usd: float = Field(gt=0, allow_inf_nan=False)


class Completion(BaseModel):
    request_id: str
    provider: str
    model: str
    content: str
    usage: Usage | None
    estimated_cost_usd: float | None = Field(ge=0, allow_inf_nan=False)
    cost_estimate_complete: bool
    cache_status: str
    retry_count: int = Field(ge=0)
    budget: BudgetReceipt | None = None


def permitted_targets():
    return tuple({value.strip() for value in os.getenv(name, "").split(",") if value.strip()}
                 for name in ("AI_GATEWAY_ALLOWED_PROVIDERS", "AI_GATEWAY_ALLOWED_MODELS"))


def complete(base, key, stage, system, content, *, budget=None):
    endpoint = urlsplit(base)
    if (endpoint.scheme != "https" and not (
            endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
        )) or not endpoint.hostname or endpoint.username or endpoint.query or endpoint.fragment:
        raise ValueError("Use an HTTPS Gateway origin or a local loopback listener.")
    policy = os.getenv(f"AI_GATEWAY_{stage.upper()}_POLICY") or os.getenv("AI_GATEWAY_POLICY", "configured")
    if policy not in {"configured", "always_cheapest", "always_strongest", "auto"}:
        raise ValueError("Unknown AI Gateway routing policy.")
    timeout = float(os.getenv("AI_GATEWAY_TIMEOUT_SECONDS", "45"))
    if not math.isfinite(timeout) or not 0 < timeout <= 120 or len(system) + len(content) > 50000:
        raise ValueError("AI Gateway request exceeds the supported timeout or content bounds.")
    providers, models = permitted_targets()
    if not providers:
        raise ValueError("Configure the Gateway provider allowlist.")
    headers = {"Authorization": f"Bearer {key}"}
    # Inspect the configured pool before sending source. Use a dedicated trusted
    # instance so its routing configuration remains stable during execution.
    with httpx.Client(timeout=timeout / 2, trust_env=False) as client:
        if budget is not None:
            capability = client.get(base.rstrip("/") + "/v1/console/request-budget", headers=headers)
            capability.raise_for_status()
            if capability.json() != {"version": 1}:
                raise ValueError("The Gateway did not advertise the strict budget contract.")
            payload = {"budget": {**budget, "allowed_providers": sorted(providers), "allowed_models": sorted(models),
                                  "timeout_seconds": timeout / 2}}
        else:
            payload = {}
        inventory = client.get(base.rstrip("/") + "/v1/console/models", headers=headers)
        inventory.raise_for_status()
        targets = inventory.json()
        if not isinstance(targets, list) or not targets or any(
            not isinstance(target, dict) or target.get("provider") not in providers
            or (models and target.get("model") not in models)
            for target in targets
        ):
            raise ValueError("The configured Gateway pool exceeds the allowed targets.")
        response = client.post(base.rstrip("/") + "/v1/chat", headers=headers, json={
            **payload, "policy": policy, "use_cache": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        })
    response.raise_for_status()
    return Completion.model_validate(response.json()), policy
