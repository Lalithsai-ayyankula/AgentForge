# Workflow architecture and controlled comparison

## Strategies

| Selector | Implementation |
| --- | --- |
| `agentforge-single-agent-v1` | Uses the exact saved benchmark specification and its approval. One coding role implements and self-corrects from deterministic status summaries. No planner, failure-analysis model, or AI reviewer is invoked. |
| `agentforge-workflow-v1` | Original separate analysis, specification, planning, coding, diff-only review and failure-analysis stages. |
| `agentforge-workflow-v2` | Retains analysis, specification, planning and coding. The reviewer gets bounded source context and verification summaries. Deterministic validation handles supported claims, and corrections operate from a preserved candidate. |

All three use the same pinned baselines, specification approval, writable scope, Docker configuration, protected evaluator, and per-trial token, cost and time budgets. Ordinary trials do not publish. Application tasks default to v1 and can be switched to v2 with `AGENTFORGE_WORKFLOW` before task creation. The single-agent profile is available in the benchmark CLI.

## Review context and validation

V2 reviewer prompts and rules are identified in the review event and persisted alongside source digests. For small changed files, the reviewer gets full numbered source. For larger files, selection prioritizes imports, changed functions and classes, nearby lines, and then callers found in unchanged files within the approved source scope. It supplies at most five files and an 8,000-byte source allowance, plus at most 5,000 bytes of diff. The router reserves the serialized input against the run token budget and caps reviewer output at 2,000 tokens. The reviewer also receives the approved specification, relevant conventions from repository analysis, and verification command names, statuses and exit codes. Protected cases, expected responses, raw oracle outputs and references are excluded.

Findings include severity, category, a source anchor, an exact quote, expected and observed behavior, an acceptance-criterion reference when applicable, and a suggested correction. Validation verifies the quote at its claimed location. It checks top-level imports, declared defaults, named deterministic check outcomes, and a narrow case of newly introduced direct dynamic evaluation of endpoint input. Findings are marked confirmed, contradicted, unverified, or informational. Model confidence and test success alone cannot prove a claim.

Only confirmed critical or high findings trigger reviewer-driven correction. A contradicted claim cannot trigger a correction. An unverified high-risk finding or a repeated unresolved confirmed blocker escalates to human review. V2 persists a digest-bound candidate immediately after verification, then links the review decision to it in a separate event. If a correction regresses, further repairs start from the verified checkpoint where possible. A checkpoint with an unresolved blocking claim is preserved for inspection and has no publication approval path.

## Provider pacing and usage

The historical 27-run Groq baseline contains 266 requests and 108 recorded provider retries. 107 retries followed HTTP 429 and one followed invalid structured output. A high retry rate was mainly a provider throughput issue. Pacing coordinates benchmark calls to a provider through a file lock and shared Retry-After gate. It honors provider timing, adds bounded jitter to retry waits, and records deferred dispatch separately from requests. Existing daily quota and fallback controls remain in effect, with fallback disabled for the controlled experiment.

Each run records successful and failed calls, usage present or missing, known token totals, known partial estimated cost, and full, partial, or unavailable pricing. Actual billing is unavailable. A timed-out or rate-limited request with no usage never gets a fabricated token count or zero cost.

## Reproduce

Use the same locally built sandbox image and Groq key. Verify the evaluators first. The controlled scheduler rotates strategy order per task and associates each planned cell with one task and three execution profiles.

```powershell
python -m benchmarks.validate --concurrency 3
python -m benchmarks.run --suite all --tasks atomic-transfer,cart-discount,indexed-lookup --workflow agentforge-workflow-v2 --paced --provider groq --model openai/gpt-oss-120b
python -m benchmarks.run --suite all --workflow agentforge-workflow-v2 --paced --provider groq --model openai/gpt-oss-120b
python -m benchmarks.run --suite all --compare --provider groq --model openai/gpt-oss-120b --suite-manifest benchmarks/results/suites/my-comparison.json
python -m benchmarks.report --suite-manifest benchmarks/results/suites/my-comparison.json --format json
```

Results distinguish end-to-end workflow success from whether a candidate passed every independent check at least once. A passing single-agent candidate is not penalized for having no internal reviewer. The matched report includes only complete cells with the same task baseline, provider, model and recorded workflow source snapshot. It retains every attempted trial separately, including provider failures. Older runs are descriptive evidence rather than matched controls. The protected HTTP probe remains suitable for controlled candidates only. Its expected responses stay outside Docker, but the candidate process is not a tamper-proof black box.

## Campaign budgeting and recovery

A fresh comparison can schedule all task profiles while limiting execution to one matched pilot. Running beyond the pilot requires both explicit total campaign limits.

```powershell
python -m benchmarks.run --suite all --compare --pilot-task pagination --provider groq --model openai/gpt-oss-120b --suite-manifest benchmarks/results/suites/my-recovery.json --max-suite-cost 3 --max-suite-seconds 360
python -m benchmarks.run --resume benchmarks/results/suites/my-recovery.json --provider groq --model openai/gpt-oss-120b --max-suite-cost 30 --max-suite-seconds 3600 --cooldown 5
python -m benchmarks.report --suite-manifest benchmarks/results/suites/my-recovery.json --format json
```

`--max-suite-cost` is a total estimated obligation and reservation limit, while `--max-suite-seconds` is a total elapsed campaign limit. The live scheduler reserves each trial's maximum before dispatch. Missing model-call costs stay provisioned. Complete usage releases the unused reserve, and a terminal pre-dispatch environment error releases the reserve when the worker evidence confirms no model request occurred. Billing is independently recorded when supplied. Legacy holds remain unconfirmed. The worker starts and resumes only after checking provider configuration, Docker, the required image, pinned sources, and real evaluator initialization. An infrastructure failure pauses the campaign and records the reason.

Use `--recover-run RUN_ID` on resume to append a separate recovery trial for a recorded failure. Reusing the same recovery argument keeps the existing recovery slot. Terminal outcomes are retained. To recover an interrupted worker without a terminal artifact, first confirm the worker has exited, then use `--recover-interrupted`. The runner checks a worker lease before cleanup and retains an unknown-cost hold for the interrupted attempt. Resume with a larger explicitly specified limit to extend a budget. A resume that schedules zero work prints its stop reason.

## Phase 6 adaptive routing

`agentforge-adaptive-v1` runs after specification approval. It uses the approved scope and requirements, risk and complexity, bounded source context, test coverage signals, and remaining token allowance. A scoped low-risk task with independent checks uses coding and verification. Moderate risk or uncertain coverage adds grounded review. Multiple files, elevated risk, and security, dependency, or transaction signals add planning and grounded review. A tight budget can stop a path before coding. The router still enforces its reservations on each model call.

Fast and selective execution can promote once to full execution inside the existing correction allowance. A conclusive failed verification, a rejected scope violation, a confirmed blocking review finding, or a candidate diff with elevated risk or implementation size can trigger promotion. Plans can narrow the approved file scope. Protected checks and operator approval continue to apply to every path. An unresolved blocking reviewer finding goes to human review.

Live application V2 and adaptive review persist a candidate checkpoint before sending the review request. A provider failure can move the run to **Verified awaiting review**. The authenticated resume operation reloads the pinned base, reapplies scoped edits, validates the checkpoint digest, verifies source hashes, compares Docker image and evaluator fingerprints, and enforces a 24-hour validity window. It restores accounted tokens and estimated cost before calling required review. A stale checkpoint or a worker interruption during review requires human resolution. A resumed review with blocking findings also requires human resolution. An accepted review moves to final approval with a fresh artifact digest.

### Native AI Gateway

`ai_gateway` explicitly selects the sibling service's `POST /v1/chat`. The existing OpenAI-compatible `gateway` alias remains available. Configure the native adapter as follows.

| Setting | Function |
| --- | --- |
| `AI_GATEWAY_URL`, `AI_GATEWAY_TOKEN` | HTTPS Gateway origin or local loopback listener and Bearer credential |
| `AI_GATEWAY_POLICY`, `AI_GATEWAY_<STAGE>_POLICY` | Default and optional stage preference using `configured`, `auto`, `always_cheapest`, or `always_strongest` |
| `AI_GATEWAY_ALLOWED_PROVIDERS`, `AI_GATEWAY_ALLOWED_MODELS` | Required provider allowlist and optional model allowlist. AgentForge checks the advertised pool, including fallback, before sending source and validates the served target. Use a trusted dedicated instance with stable routing configuration. |
| `AI_GATEWAY_TIMEOUT_SECONDS` | HTTP timeout setting. AgentForge allocates half to each of the catalog and chat requests. Configure Gateway's own upstream deadline inside this envelope. |
| `AI_GATEWAY_ALLOW_UNBOUNDED_REQUEST`, `MAX_RUN_TOKENS`, `MAX_RUN_COST_USD` | Explicit allowance for a Gateway without enforceable per-request caps and AgentForge's pre-dispatch reservation and post-response accounting. Missing usage or incomplete cost closes the run budget. |
| `LLM_PROVIDER_ORDER`, `LLM_FALLBACK_ENABLED` | Direct execution remains the default. An explicit list such as `ai_gateway,groq` permits direct fallback when Gateway configuration is missing. |

Gateway owns upstream model selection, provider fallback, and retries. Configure those on the Gateway instance. AgentForge makes one chat request per stage attempt and stops after ambiguous errors. The adapter sends bounded system and user text with cache disabled. The Gateway chat API has no tool schema or structured output field. AgentForge validates JSON against each stage's Pydantic schema. The Gateway's separate agent endpoint owns its own tools and is outside this integration. Credentials stay in the host processes. For a containerized AgentForge worker, configure a Gateway address reachable from that worker.

