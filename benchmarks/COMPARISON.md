# Phase 5 comparison

## Baseline and methodology

The archived v1 Groq baseline has 24 successes in 27 executions across ten distinct tasks. It averaged 41.209 s with a 37.313 s median and 62.281 s P90. Provider retries occurred on 22 of 27 runs and coding corrections on 7 of 27. Complete estimated pricing was available on five runs and averaged $0.002771016. This archive is diagnostic evidence, not a matched control for the fresh trials.

The fresh suite schedules single-agent, v1, and v2 on the same pinned task and Groq model, rotating order by task. It uses the same independent evaluator and approval for each strategy, keeps fallback disabled and enables coordinated dispatch for every arm. Functional success means at least one candidate passed all independent checks. Workflow success also requires the strategy's applicable review gate. Matched cells require all three observations and the same recorded snapshot, model and workflow source hashes. A planned cell blocked before a model request is called out separately.

## Targeted v2 diagnostics

| Task | Functional result | Workflow result |
| --- | --- | --- |
| Atomic transfer | Pass | Pass. Review identified no blocking finding. |
| Cart discount | Pass | Failed. Groq returned HTTP 429 during review. |
| Indexed lookup | Pass | Pass. The protected miss case passed without a correction. |

Three of three candidates passed independent checks and two of three workflows passed. Average trial duration was 16.557 s. There were no coding corrections or human interventions. One complete estimated cost was $0.003391. These diagnostic trials informed checkpoint persistence before reviewer dispatch and are reported separately from the matched comparison.

A separate offline evidence replay applied the original v1 transaction and cart candidate patches to their exact pinned baselines. The v2 validator classified both original blocking claims as contradicted. The transaction import binding was present, and the cart model field default matched the baseline. The replay is saved as `results/phase5-historical-review-replay.json`. It exercised the deterministic validator without making any model requests or rerunning the live trials.

## Broad v2 run

The broad suite attempted four tasks within its 720-second suite budget. Pagination passed end to end. Authorization passed deterministic verification, but provider rate limiting interrupted review. The verified candidate retained its checkpoint and remained gated. Atomic transfer was blocked in planning and cart discount was blocked by a provider 429. The other six tasks are recorded as `NOT_EXECUTED`. Two of four candidates passed verification and one of four workflows passed. These results are dominated by provider availability, so the lower workflow completion rate cannot be attributed to reviewer policy.

Preflight confirmed all ten baseline/reference/regression verdicts and counts match Phase 4. The evaluator hash also matches. Neither the broad run nor the matched schedule modified draft PR #1.

## Fresh three-strategy comparison

The 30-slot comparison exhausted its 900-second wall-clock budget while honoring Groq Retry-After delays. Six attempts were recorded and 24 were marked `NOT_EXECUTED`. Atomic transfer and cart discount each have one observation per strategy; only cart discount dispatched model requests in all three arms. No comparison attempt produced a candidate patch, so these observations describe availability, not relative implementation quality.

| Strategy | Attempts | Verified candidates | Workflow passes | Terminal evidence |
| --- | ---: | ---: | ---: | --- |
| Single agent | 2 | 0 | 0 | One pre-dispatch cooldown and one HTTP 429 in coding |
| V1 multi-agent | 2 | 0 | 0 | HTTP 429 in specification and in analysis |
| V2 multi-agent | 2 | 0 | 0 | HTTP 429 in both specification attempts |

The comparison made eight LLM requests across the six attempts. No attempt had complete pricing. Known partial estimates remain in the per-run records. The end-to-end success denominator includes the provider-blocked runs. The experiment cannot establish a change in retry overhead, cost, latency, reviewer precision, or implementation success between the three strategies.

The original approval, regressions and protected expectations remain unchanged. The targeted diagnostic and historical replay establish the specific reviewer mechanisms addressed, independently of the interrupted live comparison. Resume remaining slots with the same Groq configuration and a renewed wall-time budget after provider capacity returns. Previously failed slots remain part of this campaign.

The local reports are `results/phase5-comparison.json`, `results/phase5-comparison.csv`, `results/phase5-targeted.json` and `results/phase5-v2-full.json`. Suite manifests preserve the per-slot status and are required for resumption.

## Budget recovery and fresh pilot

The retained original campaign later recorded six failed attempts and nine Docker environment errors. All fifteen entries held $1 each under the old accounting, exhausting the $15 estimated reservation limit at 918.749 seconds. Each of the nine environment-error summaries recorded zero model requests. The $15 was a reservation total. No actual provider billing was available. Because deaths before dispatch consumed the same budget as model failures, the original campaign could not furnish a representative coding comparison. Its manifest and run evidence were retained.

The corrected scheduler holds the full per-trial reserve during execution, settles complete usage at its known estimate, releases reservations for verified pre-dispatch environment failures, and keeps a conservative hold for missing usage. Runtime checkpoints and the suite report separate active reserves, known estimated cost, unresolved holds, and billing.

The fresh pagination pilot passed preflight and independent verification in all three strategies on the same historical commit and image. Every workflow passed. These are single observations on one task.

| Strategy | Trial latency | Model requests | Provider retries | Pricing |
| --- | ---: | ---: | ---: | --- |
| Single agent | 11.125 s | 1 | 0 | Complete estimate of $0.00054734 |
| V1 multi-agent | 19.625 s | 5 | 0 | Complete estimate of $0.00277020 |
| V2 multi-agent | 37.015 s | 8 | 3 | Known partial estimate of $0.00287605 |

The pilot recorded $0.00619359 in known estimates and $0.99712395 in conservative unconfirmed cost holds. Provider billing remained unavailable. The user subsequently approved a $30 estimated reservation cap and a 60-minute campaign limit for the remaining 27 profiles.

## Completed recovery comparison

The campaign finished all 30 trials in 988.281 seconds. All ten tasks formed matched cells, and every arm dispatched model requests. Their recorded base snapshots, approved specification digests, protected-case hashes, evaluator hash, and sandbox image matched across each cell. Pagination used the pilot's two-second dispatch cooldown. The 27 resumed profiles used a five-second cooldown, shared by all strategies for each remaining task.

| Strategy | Independent verification | Workflow passes | First coding attempt passes | Average / median trial time | Runs with provider retries | Runs with coding corrections | Fully priced trials |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single agent | 10/10 | 10/10 | 9/10 | 9.277 / 8.273 s | 7/10 | 1/10 | 3/10 |
| V1 multi-agent | 8/10 | 8/10 | 7/10 | 35.139 / 32.829 s | 8/10 | 2/10 | 2/10 |
| V2 multi-agent | 10/10 | 8/10 | 8/10 | 42.036 / 42.461 s | 10/10 | 0/10 | 0/10 |

Overall, 28/30 trials produced an independently verified candidate, 26/30 passed the full workflow, and ten distinct tasks were solved. Twenty-four passed on their first coding attempt. There were 71 provider retries, zero unplanned human interventions and zero observed review-induced regressions. V2 recorded two unverified findings and zero contradicted findings. The comparison has no independently adjudicated V1 false-positive rate.

All four failed outcomes remain in the report. V1 atomic transfer exhausted corrections after failing verification. V1 cart discount exhausted retries during coding. V2 atomic transfer and cart discount passed deterministic verification, then Groq returned HTTP 429 during review. There were no Docker environment errors and all planned slots finished.

Known estimated usage totaled $0.06144972, with $24.94678951 held for unconfirmed usage and $4.99176077 available under the approved $30 cap. Five trials had complete estimated pricing, averaging $0.001647846. Actual provider billing was unavailable. These are descriptive outcomes from one observation per task and strategy, with different provider exposure and review gates.

The combined evidence is in `results/phase5-recovery-comparison.json` and `results/phase5-recovery-comparison.csv`. The standalone ten-task evaluator preflight is `results/phase5-recovery-preflight.json`. The recovered campaign is separate from the original `results/suites/phase5-comparison.json`, whose hash was verified unchanged.

See the [workflow guide](WORKFLOWS.md) for reproduction commands and the [failure analysis](FAILURE_ANALYSIS.md) for the original candidate defects and review errors.
