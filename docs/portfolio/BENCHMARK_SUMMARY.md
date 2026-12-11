# Benchmark summary

The Phase 5 live matched comparison ran ten matched tasks with the same Groq model, one historical issue and nine synthetic tasks. All ten tasks were solved across historical attempts. Independent verification passed on 28 of 30 matched executions and the complete workflow passed on 26.

| Strategy | Independent verification | Workflow passes | Median |
| --- | --- | --- | ---: |
| Single agent | 10/10 | 10/10 | 8.27 s |
| Multi-agent V1 | 8/10 | 8/10 | 32.83 s |
| Multi-agent V2 | 10/10 | 8/10 | 42.46 s |

The controlled tasks often had narrow, testable scope. Single-agent execution avoided planning and review calls that could add latency or incur rate limits. V2 verified all ten candidates, and review availability affected complete workflow success. Evidence-grounded review compares claims with pinned source and verification, and recoverable checkpoints preserve completed work through review outages.

| Phase 6 pagination pilot | Requests | Wall time |
| --- | ---: | ---: |
| Single agent | 1 | 12.45 s |
| Multi-agent V2 | 3 | 15.02 s |
| Adaptive | 1 | 11.17 s |

All three Phase 6 trials passed. The adaptive strategy selected one coding call and mandatory independent checks. Their combined usage estimate was $0.00292. These small studies characterize this task set. They do not establish statistical superiority or general savings. Some historical requests lack usage or complete pricing. Unknown usage requires conservative reservations, and reservations are not billing. [Phase 5 evidence](../../benchmarks/COMPARISON.md) · [Phase 6 evidence](../../benchmarks/PHASE6.md)

The V1.0 Gateway pilot is separate. It verifies one budgeted coding call and its Docker checks, without a matched strategy comparison. [V1.0 Gateway pilot](../evidence/gateway-live.json)
