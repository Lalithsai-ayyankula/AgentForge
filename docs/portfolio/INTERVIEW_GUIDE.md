# Interview guide

## 30 seconds

AgentForge is a local AI development tool that turns maintenance tickets into verified patches. I built approval checkpoints, an adaptive workflow router, and reproducible benchmarks. An operator approves the specification and the final artifact. Docker checks the code before it can become a GitHub draft.

## Two minutes

Developers need evidence that an AI-generated patch meets a ticket. AgentForge pins the source, generates a specification, waits for approval, and proposes scoped edits. I started with several stages to separate planning, coding, and checking, then ran a matched comparison. Single-agent execution passed all ten tasks and spent fewer calls on narrow fixes. V2 passed verification on all ten but completed eight workflows, which motivated deterministic routing and recoverable reviewer checkpoints. Protected expectations are evaluated by the host, and the container has restricted permissions and no network. The release is for controlled repositories.

## Five minutes

Use the two-minute explanation, then walk through the [local demo](DEMO_SCRIPT.md). Explain why a simple one-file task might need one coding request while authentication, transactions, or multiple files can require planning and grounded review. Describe how V2 checks claims against source and verified results, and sends unresolved findings to an operator. Show the exact artifact digest gate. Explain provider pacing, bounded retries, estimates versus reservations, and recovery after failed reviews. Close with the matched benchmark, the candidate/probe trust limitation, and the optional Gateway boundary.

## Technical follow-ups

- **Reproducibility** uses pinned snapshots, approved specs, protected cases, versioned strategy identifiers, recorded usage and a fixed provider in matched comparisons.
- **Reviewer false positives** are checked against pinned evidence. Blocking unresolved claims require operator review.
- **Provider limits** use bounded backoff and shared cooldowns. Missing usage keeps a conservative hold in benchmark accounting.
- **Security** includes non-root restricted Docker, protected paths, known credential redaction, host-held expected results, and two operator approvals. This is not an arbitrary hostile-workload evaluator.
