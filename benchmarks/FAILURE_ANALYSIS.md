# Phase 4 live failure analysis

The first pass and follow-up trials used Groq `openai/gpt-oss-120b`, the `standard-multi-stage` pipeline, and `agentforge-workflow-v1`. These were the two unsuccessful executions. Later successes remain separate trials.

| Task and evidence | Terminal stage | Evidence and likely cause | Improvement to evaluate next |
| --- | --- | --- | --- |
| `atomic-transfer`, run `b4ec5f6e35324ee699fa794b0caadc8a` | Verification after three corrections | The first candidate passed both regressions, all three protected cases and Bandit. The reviewer reported missing `sqlite3` and `closing` imports, although neither import was removed by that patch. A later correction changed the endpoint from query input to a request body, and subsequent verification rejected it. A separate follow-up passed. | Provide the reviewer with bounded context from the changed files. Preserve verified public contracts in correction prompts and check whether review claims agree with execution evidence. |
| `cart-discount`, run `cf22a992dd224034b77618f7da1f1168` | Provider failure during coding correction | The first candidate passed two regressions, five protected checks and Bandit. Review assumed an omitted code would be `None`, despite the existing empty-string default and a passing regression for omitted code. The coding correction received HTTP 429 responses and an invalid structured response before exhausting retries. A separate follow-up passed. | Include unchanged model defaults in review context and evaluate a slower request dispatch policy under the same model and budgets. |

Eighteen planned follow-up trials were marked `NOT_EXECUTED` after the campaign reached its configured estimated-cost reservation limit. They are absent from the execution success-rate denominator and remain listed in the suite manifest. The reserved amount is a conservative scheduling figure, separate from actual provider billing and from the estimated costs of calls with complete usage.

No prompt, acceptance criterion, regression fixture, or protected expected response was modified in response to these failures. Changes to review or correction behavior should use a new workflow version and retain this suite as a comparison baseline.

## Additional v1 indexed-lookup failure

Run `a58217d31c4b4b4babdc17cb19736e29` failed verification before review on every candidate. Pytest and Bandit passed, but every attempt passed only two of three protected cases. Candidate patches found existing items via dictionary access and handled a missing key through a separate membership/fallback path. This missed the required observed keyed lookup on a miss. Later attempts also reported zero or 4,096 probes for the miss. The reviewer never saw a candidate; this was a genuine implementation/evaluator mismatch. A focused correction should preserve the one-lookup contract for both hits and misses. The protected case was retained unchanged.

## Gate behavior in v2

The targeted v2 transaction and lookup trials passed. The targeted cart candidate passed deterministic verification, but its review call exhausted temporary HTTP 429 retries. This was a provider failure after functional success. The v2 implementation subsequently moved checkpoint persistence ahead of the review request, so a provider failure keeps the verified candidate available for inspection without authorizing publication.

In the subsequent v2 suite, the authorization candidate passed verification and was saved in checkpoint `7b60ba3983ba4742a7100431651b74cb/checkpoints.json`. Groq returned HTTP 429 during review with a 499-second Retry-After. The workflow failed at the provider boundary while retaining the verified patch. The shared scheduler observed the delay. When it resumed, the transaction planning call received another 429 with a 148-second Retry-After. These failures do not establish a defect in either candidate.
