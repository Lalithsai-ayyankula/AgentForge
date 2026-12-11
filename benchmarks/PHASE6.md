# Phase 6 adaptive evaluation

The completed Phase 5 matched comparison covered ten tasks and 30 live trials. Independent verification passed in 28 trials and the complete workflow passed in 26. The single-agent strategy had the shortest median latency and passed all ten tasks. V2 passed independent checks on all ten tasks and reached workflow success on eight. The separate Phase 5 pagination pilot remains separate from that comparison.

The Phase 5 review failures showed a gap between functional success and workflow completion. The cart review exhausted temporary HTTP 429 retries after verification. The authorization candidate also passed verification before its review encountered HTTP 429 with a 499-second Retry-After. Saved Phase 5 checkpoints retain their original evidence. Phase 6 checkpoints add recovery provenance for newly verified candidates.

## Matched design

| Configuration | Workflow | Model policy |
| --- | --- | --- |
| A | Single agent | Fixed Groq model |
| B | Context-aware V2 | Same fixed Groq model |
| C | Adaptive | Same fixed Groq model |
| D | Adaptive | Native AI Gateway routing |

The fixed-model comparison starts all strategies from a single approved specification on the same pinned snapshot and uses identical protected tests, evaluator definitions, sandbox settings, and run limits. The benchmark simulates specification approval using its frozen fixture and stops successful execution before final human approval. Evaluate A versus B and C for differences in orchestration. Compare C versus D for the additional effect of model routing when the Gateway can enforce comparable ceilings.

The historical pagination issue is the pilot task. The synthetic Phase 5 tasks are existing development and regression evidence. They should retain their synthetic labels. Phase 6 routing uses no benchmark IDs or reference patches. This pilot provides no held-out generalization evidence. Future generalization trials should freeze the policy first and use independently defined tasks, preferably additional real repository issues.

## Verification and reproduction

The sibling Gateway application is exercised in-process against its real ASGI contract with a mocked upstream. This checks Bearer authentication, provider inventory lookup, native chat messages, structured response validation, and actual usage fields returned by the Gateway application. The native chat contract does not accept caller-managed tools or enforce a caller-provided token or cost ceiling. D remains outside the strictly budgeted live pilot. A live Gateway trial and larger campaigns require separate authorization and compatible enforced ceilings.

Run the fixed-model pilot with a fresh output directory and explicit limits.

```powershell
$env:PYTHONPATH = '.deps'
python -m benchmarks.validate --concurrency 3 --output benchmarks/results/phase6-preflight.json
python -m benchmarks.run --suite all --tasks pagination --compare-adaptive --provider groq --model openai/gpt-oss-120b --results benchmarks/results/phase6-reproduction --suite-manifest benchmarks/results/phase6-reproduction/suite.json --max-suite-cost 3 --max-suite-seconds 240
python -m benchmarks.report --results benchmarks/results/phase6-reproduction --suite-manifest benchmarks/results/phase6-reproduction/suite.json --format json
```

To include the real Gateway ASGI contract in the backend test run, set `AGENTFORGE_GATEWAY_SOURCE` to the sibling repository path and make its dependencies available to the AgentForge test interpreter.

## Live pagination pilot

All three trials used Groq `openai/gpt-oss-120b` and passed independent verification on their first coding attempt. All reached final artifact approval. The adaptive trial selected the fast path.

| Strategy | Verification | Workflow success | Requests | Wall time | Estimated cost |
| --- | --- | --- | ---: | ---: | ---: |
| A. Single agent | Passed | Passed | 1 | 12.454 s | $0.00054734 |
| B. V2 | Passed | Passed | 3 | 15.015 s | $0.00188657 |
| C. Adaptive | Passed | Passed | 1 | 11.172 s | $0.00048770 |
| D. Adaptive with Gateway | Pending | Pending | — | — | — |

Across A–C, median wall time was 12.454 seconds and mean wall time was 12.880 seconds. The suite used $0.00292161 in complete estimates across five requests. Actual billing is unavailable. There were zero provider retries, review rejections, escalations, review regressions, unplanned interventions, and security violations. Escalation and checkpoint recovery were exercised in automated tests. The added candidate-diff escalation guard was verified locally after the live run. One task and one trial per configuration cannot establish generalization, latency superiority, or cost savings.

The [pilot manifest](results/phase6-pilot/suite.json) identifies every trial and the [Docker preflight](results/phase6-preflight.json) records all ten passing evaluators.
