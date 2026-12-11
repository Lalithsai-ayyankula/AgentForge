# Benchmark task catalog

The suite contains one historical AgentForge issue and nine synthetic FastAPI fixtures. Synthetic tasks model common engineering work and are labeled as such in the definitions and reports.

| Task | Category | Difficulty | Origin | Protected coverage |
| --- | --- | --- | --- | --- |
| pagination | Pagination | Easy | Historical | Defaults, next page, partial page, exact end, past end, zero limit |
| quantity-validation | Input validation | Easy | Synthetic | Lower and upper bounds, valid boundaries, missing and noninteger inputs |
| shipping-total | Business logic | Easy | Synthetic | Before, at and above free-shipping threshold, invalid subtotal |
| missing-product | Error handling | Easy | Synthetic | Unknown IDs, positive-ID validation, existing product |
| catalog-search | Search and filtering | Medium | Synthetic | Case and whitespace normalization, combined filters, order, no matches |
| duplicate-subscriber | Duplicate prevention | Medium | Synthetic | Normalized duplicate, original spelling, distinct records |
| admin-permission | Authorization | Medium | Synthetic | Missing or unknown identity, viewer denial, administrator access |
| atomic-transfer | Transaction consistency | Medium | Synthetic | Missing destination, self-transfer, valid transfer and balances |
| indexed-lookup | Performance | Hard | Synthetic | Hits and miss, one observed lookup without catalog iteration |
| cart-discount | Multi-file feature | Hard | Synthetic | Rounding, normalized codes, unknown codes, empty cart, both modules modified |

Historical pagination is pinned to the original GitHub base commit. Each synthetic baseline has a SHA-256 manifest covering every source and regression file. Its task specification is bound to that exact manifest by a fixture approval policy. The policy does not impersonate a human approval. Comparator responses, reference implementations and intentional regression fixtures are used in preflight only.

## Evaluation methodology

Preflight runs the same Docker checks on the buggy baseline, a correct reference, and a regression mutant. A valid evaluator rejects the baseline in at least one protected case, accepts the reference with every required check passing, and detects the deliberate regression. Existing regression tests and Bandit also run on every agent candidate. The performance probe instruments the candidate's catalog dictionary to detect scans independently of the reported count.

All ten evaluators passed preflight. Additional Docker checks rejected a scan that falsely reported one lookup, an incorrectly rounded cart discount, and validation that omitted the lower quantity bound.

During a live trial the model sees the original ticket, scoped source and approved specification. It receives only check statuses during correction. Protected HTTP request inputs are visible to the running service; expected responses and comparison logic stay in the trusted runner. Reference files are never materialized in candidate containers. The Docker and in-process probe design is suitable for controlled candidates and does not provide a tamper-proof boundary against hostile code.

A run is successful only after all required checks and independent review pass. Provider failures stay in the end-to-end denominator. Coding-stage success is reported among runs that reached coding. Task coverage counts distinct IDs and never treats repeated pagination runs as additional solved tasks. Estimates use configured model rates and provider usage. Incomplete usage remains unavailable.

