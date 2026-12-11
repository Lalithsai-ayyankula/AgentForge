# Controlled failure learning

The worker records authenticated application failures as evidence-backed proposals in SQLite. Each proposal carries task and run IDs, stage and classification, durable event references, candidate corrective action, a suggested regression test and rule, expected benefit, regression risk, validation requirements, and review status. The runtime leaves root cause unknown when the trace establishes only a symptom.

Inspect proposals in **Observability**. An authorized operator can reject an item or approve the exact proposal digest and record regression validation evidence. Approval creates an immutable decision with the actor and time. It records an operator attestation. Deployment remains a separate version-controlled change with review and test evidence. The learning system never applies changes to prompts, permission boundaries, tests, evaluators, or routing rules.

Historical examples for reviewing proposals:

| Failure | Evidence and proposed regression |
| --- | --- |
| Transaction reviewer import false positive | Phase 4 `b4ec5f6e35324ee699fa794b0caadc8a`. Compare an import claim with the complete pinned file. |
| Cart default-argument false positive | Phase 4 `cf22a992dd224034b77618f7da1f1168`. Exercise an omitted argument and compare the observed default. |
| Indexed lookup miss | Phase 4 `a58217d31c4b4b4babdc17cb19736e29`. Keep the existing observed keyed-lookup requirement on misses. |
| Docker image unavailable | Phase 5 pre-dispatch Docker environment failures. Require a passing image preflight before provider dispatch. |
| Incorrect reservation retention | Phase 5 recovery campaign. Test verified pre-dispatch releases and preserve holds for ambiguous usage. |
| Review-stage provider failure | Authorization run `7b60ba3983ba4742a7100431651b74cb`. Keep approval gated and resume required review from a verified checkpoint. |

See [historical failure evidence](../benchmarks/FAILURE_ANALYSIS.md) and [Phase 5 budget recovery](../benchmarks/COMPARISON.md).
