# Optional AI Gateway integration

AgentForge supports direct providers independently of the sibling AI Gateway. The strict integration uses the sibling Gateway?s Bearer-authenticated `GET /v1/console/request-budget` capability, advertised routing targets, and `POST /v1/chat`. The strict adapter checks the capability before sending repository content and requires a budget receipt before accepting a result. Older Gateway callers can omit the budget field and retain the existing chat behavior.

The strict chat contract bounds the input estimate, requested output cap, provider deadline, allowed models and providers, cumulative estimated cost, and total attempts. It uses one ledger for the primary request, retries and any configured fallback. Before dispatch it reserves the UTF-8 and framing input estimate plus the output allowance at configured rates. Failed attempts retain their reservation because their usage can be unknown. The receipt reports the shared reservation, while successful response usage gives a separate estimate. AgentForge debits the receipt from the remaining run allowance. Errors after ambiguous dispatch close the local budget.

The currently supported strict target is Groq?s `openai/gpt-oss-120b` at its official endpoint. The Gateway sends `max_completion_tokens`, uses JSON object mode, and checks the returned model and usage. Unsupported targets, missing pricing, missing usage, and responses exceeding the budget contract are rejected. Strict verification depends on the configured provider honoring the output cap and reporting usage accurately. Reservations are estimates using configured prices, separate from provider billing. [Groq chat completion API](https://console.groq.com/docs/api-reference)

## Configuration

Run the updated sibling Gateway with its own Bearer token, Groq credentials, model and nonzero input/output pricing for the strict target. Keep prompt logging disabled for repository data. Configure AgentForge with:

```dotenv
LLM_PROVIDER_ORDER=ai_gateway
LLM_FALLBACK_ENABLED=false
AI_GATEWAY_URL=http://127.0.0.1:9000
AI_GATEWAY_REQUIRE_REQUEST_BUDGET=true
AI_GATEWAY_ALLOWED_PROVIDERS=groq
AI_GATEWAY_ALLOWED_MODELS=openai/gpt-oss-120b
AI_GATEWAY_MAX_RETRIES=0
AI_GATEWAY_ALLOW_FALLBACK=false
```

Set `AI_GATEWAY_TOKEN` privately. Set `MAX_RUN_TOKENS`, `MAX_RUN_COST_USD`, and a timeout consistent with your approved limits. A strict caller sends no repository source to a Gateway without the capability. The older observational path requires its separate opt-in. The standalone Gateway agent endpoint owns its tools and remains outside this chat integration.

## Verified scope

Local tests exercised the actual Gateway app with mocked upstream inference, including authentication, request ceilings, shared retries, timeout, missing usage, and AgentForge receipt accounting. One separately authorized live coding request sent the bundled pagination source and approved specification through the Gateway to Groq. It completed in 4.63 seconds including Docker checks. It recorded 1,071 input and 290 output tokens, no retries or fallback, a $0.00496438 estimated reservation, and $0.00055933 in estimated usage. Bandit and the protected demo oracle both passed. This was a single coding-stage trial and provides no comparative model-routing or live fallback evidence. See [release evidence](evidence/gateway-live.json).
