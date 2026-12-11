<div align="center">

# AGENTFORGE

### From issue to verified pull request.

**Adaptive AI orchestration · Sandboxed coding · Evidence-driven verification · Human control**

![Release](https://img.shields.io/badge/release-v1.0.0_RC-F76335?style=flat-square)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/release_validation-108_tests_passed-16803C?style=flat-square)

An AI-powered software engineering platform that transforms natural-language tickets and GitHub issues into independently verified, human-approved draft pull requests.

[Overview](#overview) · [Architecture](#architecture) · [Benchmarks](#benchmark-results) · [Quickstart](#quickstart) · [Security](#security-and-trust-boundaries)

</div>

---

## Overview

AI coding agents can generate impressive patches. The harder problem is determining whether those patches are correct, appropriately scoped, safe to execute, and ready for human review.

AgentForge addresses that problem by combining adaptive agent orchestration with restricted Docker execution, deterministic verification, evidence-grounded review and explicit approval gates. Rather than applying a heavyweight multi-agent pipeline to every ticket, it chooses an execution strategy based on the approved scope, risk, test coverage and remaining budget.

> **Core principle:** A model's assertion that code works is not evidence. AgentForge records actual verification results before a candidate can progress toward publication.

![AgentForge Mission Control — Intelligence Canvas](docs/screenshots/mission-canvas.png)

*AgentForge Mission Control — an interactive Intelligence Canvas visualizing adaptive workflow routing, agent execution, verification evidence, and human approval checkpoints. The local demo uses scripted model responses with real Docker verification.*

## Release at a glance

| 10/10 | 28/30 | 26/30 | 108 |
| :---: | :---: | :---: | :---: |
| Distinct tasks solved across attempts | Independent verification passes | Full workflow passes | AgentForge tests passed |

These are reported release-validation results, not live CI badges. The matched benchmark includes one historical task and nine synthetic tasks; the comparison is descriptive.

## What makes AgentForge different?

| Capability | Design |
| --- | --- |
| Adaptive orchestration | Selects a fast or more comprehensive execution path using task risk, scope, coverage and budget. |
| Evidence-based verification | Executes regression tests, protected acceptance checks and security checks; records real outputs. |
| Context-aware review | Grounds findings in bounded source context and validates supported claims before triggering corrections. |
| Verified checkpoints | Preserves verified candidates when review fails; required review can resume without repeating successful coding and tests. |
| Human control | Requires specification approval and content-bound final artifact approval before publication. No automatic merges. |
| Provider resilience | Coordinates rate limits, retries and cooldowns; supports direct providers and optional Gateway integration. |
| Budget accounting | Separates known estimated costs, unconfirmed reservations and actual billing when available. |
| Controlled failure learning | Converts failure evidence into versioned improvement proposals requiring authorized review. |

## How it works

1. Select an authorized repository and submit a GitHub issue or a natural-language ticket.
2. Generate and approve a structured specification with acceptance criteria and scope.
3. Select an execution strategy using the adaptive router or an explicitly configured workflow.
4. Generate and apply a candidate patch within the restricted execution environment.
5. Execute independent verification and any required review. Preserve verified checkpoints and perform bounded corrections when needed.
6. Inspect the patch, evidence and approval status. Authorize publication of a draft pull request only when all required gates are satisfied.

For example, a ticket requesting pagination for an inventory endpoint becomes an approved specification, a scoped `inventory.py` patch, protected pagination checks, a verification record and an artifact awaiting final authorization.

## Architecture

```mermaid
flowchart TD
    A[GitHub issue / ticket] --> B[Specification]
    B --> C{Human approval}
    C -->|Approved| D[Adaptive workflow router]
    C -->|Revision required| B
    D --> E[Fast path]
    D --> F[Selective path]
    D --> G[Full V2 workflow]
    E --> H[Restricted coding tools and Docker sandbox]
    F --> H
    G --> H
    H --> I[Deterministic verification]
    I -->|Failure| J[Bounded correction / escalation]
    J --> H
    I -->|Pass| K[Verified checkpoint]
    K --> L{Review required?}
    L -->|Yes| M[Evidence-grounded review]
    M -->|Confirmed defect| J
    M -->|Provider unavailable| N[Awaiting review]
    N --> M
    M -->|Cleared| O[Final artifact approval]
    L -->|No| O
    O -->|Authorized| P[Draft pull request]
    Q[Direct LLM providers / optional AI Gateway] -.-> H
    Q -.-> M
    I -.-> R[Evidence, benchmarks and observability]
    M -.-> R
```

The diagram is a conceptual overview of the release workflow; the chosen strategy determines which optional stages execute.

### Execution strategies

| Strategy | Purpose |
| --- | --- |
| `agentforge-single-agent-v1` | Minimal agent overhead with independent verification. |
| `agentforge-workflow-v1` | Original multi-stage baseline retained for reproducible evaluation. |
| `agentforge-workflow-v2` | Context-aware review, validated findings and verified checkpoints. |
| `agentforge-adaptive-v1` | Risk- and scope-aware execution selection with bounded escalation. |

All strategies retain the applicable approval and verification boundaries. Adaptive routing is not a mechanism for bypassing mandatory review or security requirements.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Backend | Python, FastAPI, SQLite |
| Frontend | React, TypeScript, Vite |
| Execution | Docker, restricted sandbox and trusted orchestration |
| Integration | GitHub API, optional sibling AI Gateway |
| Model providers | Groq, Gemini, OpenAI, Anthropic, OpenAI-compatible endpoints |
| Quality | Automated tests, Ruff, Bandit, protected acceptance checks |

## Benchmark results

### Matched architecture comparison

30 live trials: ten matched tasks × three strategies, using Groq `openai/gpt-oss-120b`.

| Strategy | Independent verification | Full workflow | First coding attempt | Median time |
| --- | ---: | ---: | ---: | ---: |
| Single agent | **10/10** | **10/10** | **9/10** | **8.27 s** |
| Multi-agent V1 | 8/10 | 8/10 | 7/10 | 32.83 s |
| Multi-agent V2 | **10/10** | 8/10 | 8/10 | 42.46 s |
| **Overall** | **28/30 (93.33%)** | **26/30 (86.67%)** | | |

There were zero unplanned human interventions, Docker environment failures or review-induced regressions in this matched campaign. Three workflow failures involved provider rate limits; one involved V1 verification.

**Key finding:** The simplest architecture achieved the highest end-to-end success and lowest median latency in this sample. V2 matched its independent verification rate, but two verified candidates could not complete review because of provider limits. This motivated adaptive orchestration rather than adding agents indiscriminately.

### Adaptive workflow pilot

| Pagination strategy | First coding attempt | Model requests | Wall time |
| --- | --- | ---: | ---: |
| Single agent | Passed | 1 | 12.45 s |
| V2 | Passed | 3 | 15.02 s |
| Adaptive fast path | Passed | 1 | **11.17 s** |

The adaptive path used two-thirds fewer model requests and approximately 25.6% less wall time than V2 in this single-task pilot. All three trials passed; combined estimated usage was $0.00292. This is not a general performance guarantee.

### Live AI Gateway integration

One budgeted coding call through the sibling Gateway produced a patch that passed Bandit and the protected pagination check.

| Metric | Result |
| --- | ---: |
| Wall time | 4.63 s |
| Estimated usage | $0.00055933 |
| Reservation | $0.00496438 |
| Retries / fallback | Disabled |

This establishes one live budgeted integration call, not comparative Gateway superiority or live fallback reliability.

### Evaluation methodology and limitations

The suite covers pagination, authorization, transactions, cart discounts, search, duplicate prevention, indexed lookup, missing-product handling, quantity validation and shipping calculations. It uses pinned repository snapshots or immutable fixtures, protected checks and retained execution evidence. All ten evaluator preflights passed during release validation.

Nine tasks are synthetic and one is historical. The matched comparison has one trial per task and strategy; no statistical superiority is claimed. Only five matched trials had complete estimated pricing, so aggregate cost-per-solved-task claims would be unsupported. Reservations are not actual API charges.

See [task catalog](benchmarks/TASKS.md), [comparison methodology](benchmarks/COMPARISON.md), [adaptive pilot](benchmarks/PHASE6.md) and [workflow guide](benchmarks/WORKFLOWS.md).

## Quickstart

### Prerequisites

- Python environment and project dependencies
- Node.js and the frontend dependencies
- Running Docker Desktop or Docker Engine
- Git and an authorized repository for live workflows
- A configured model provider for live inference

Follow [installation and startup](docs/INSTALL.md) for the exact environment setup, frontend build and sandbox image preparation. Keep credentials in a local ignored `.env` file; use `.env.example` as the configuration reference.

### Run the local demonstration

After completing the documented setup, execute from the repository root:

```bash
python -m scripts.local_demo --portable-evidence
```

Open **http://127.0.0.1:8010**.

The browser demonstration shows approval, adaptive routing, a verified patch and the publication gate. It uses scripted model responses and the real Docker verifier; it is not a live LLM trial.

### Reproduce the evaluator preflight

```bash
python -m benchmarks.validate --concurrency 1
```

### Run a live pagination benchmark

Configure `GROQ_API_KEY` locally and confirm that the scoped source can be sent to the provider. Live inference may incur charges or rate limits.

```bash
python -m benchmarks.run --task pagination --provider groq --model openai/gpt-oss-120b
python -m benchmarks.report --provider groq
```

### Run a bounded comparison pilot

Use a new manifest path for each fresh campaign. Review the budget and source disclosure before execution.

```bash
python -m benchmarks.run --suite all --compare --pilot-task pagination --provider groq --model openai/gpt-oss-120b --suite-manifest benchmarks/results/suites/my-recovery.json --max-suite-cost 3 --max-suite-seconds 360
```

The pilot pauses for authorization before continuing the larger campaign. Ordinary benchmark runs do not publish to GitHub.

## Project layout

```text
AgentForge/
├── backend/             # API, orchestration, security and tests
├── frontend/            # React application
├── benchmarks/          # Tasks, evaluators, runner and evidence
├── demo-repository/     # Controlled demonstration repository
├── sandbox-images/      # Sandbox image configuration
├── scripts/             # Local demonstration utilities
├── docs/                # Architecture, security and portfolio guides
├── .env.example         # Configuration template
├── docker-compose.yml
├── PROGRESS.md
├── SECURITY.md
└── RELEASE_NOTES.md
```

## Security and trust boundaries

AgentForge is designed for **controlled, authorized repositories**, not arbitrary hostile multi-tenant workloads.

- Restricted Docker execution: non-root operation, capability and resource limits, network and credential isolation, read-only source boundaries, timeouts and cleanup.
- Protected evaluation: expected responses and demo scoring are held outside the candidate workspace; candidate and evaluator hashes are recorded.
- Tool-level enforcement: protected edits, path traversal and credential-bearing edits are rejected by tested controls.
- Publication gates: required review, artifact-bound approval and authorization must pass before draft PR publication.
- Failure learning: proposals are versioned and reviewed by humans; approval does not deploy changes automatically.

**Known limitation:** Candidate probes still share a process with candidate Python. The current evaluator does not establish isolation against hostile code. Stronger evaluation boundaries and independently reviewed isolation are needed before supporting untrusted external workloads.

Read [Security policy](SECURITY.md), [sandbox security](docs/SANDBOX_SECURITY.md) and [Gateway integration](docs/GATEWAY_INTEGRATION.md).

## Release validation

| Check | Reported result |
| --- | --- |
| AgentForge full suite | 108 passed |
| Sibling Gateway regression suite | 69 passed |
| Fresh installation | 97 passed; 11 optional integration tests skipped |
| Docker evaluator preflight | 10/10 passed |
| Ruff and frontend production build | Passed |
| Authenticated browser demonstration | Passed |

See [release validation](docs/RELEASE_VALIDATION.md) for reproduction details and [release notes](RELEASE_NOTES.md) for publication readiness.

## Documentation

| Guide | Contents |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Components, workflow and trust boundaries |
| [Installation](docs/INSTALL.md) | Setup and startup |
| [Benchmarks](benchmarks/README.md) | Evaluation commands and evidence |
| [Gateway integration](docs/GATEWAY_INTEGRATION.md) | Budgeted model requests and limitations |
| [Failure learning](docs/FAILURE_LEARNING.md) | Evidence, proposals and approval lifecycle |
| [Project overview](docs/portfolio/PROJECT_OVERVIEW.md) | Technical and portfolio summary |
| [Release notes](RELEASE_NOTES.md) | Release candidate checklist |

## Future directions

- Expand evaluation with additional real historical repository tasks and repeated matched trials.
- Evaluate adaptive orchestration on held-out tasks.
- Measure live Gateway fallback and comparative performance with complete usage telemetry.
- Strengthen black-box evaluator separation and obtain independent security validation for hostile-workload support.

## Release status and license

**v1.0.0 release candidate** — prepared for controlled-repository use and portfolio demonstration. Publication and license selection remain subject to maintainer approval. No license grant is implied by this README; consult the repository's license file once selected.

---

<div align="center">

**Built by Ayyankula Lalith Sai Kumar**

*Orchestrate intelligently. Verify independently. Deliver responsibly.*

</div>
