# AgentForge project overview

AgentForge helps a developer turn a maintenance ticket into a reviewable code change. The developer first approves the plan that defines what the patch should do. AgentForge proposes a change, runs checks in Docker, and asks the developer to approve the exact artifact before it can open a draft pull request.

The dashboard is React and TypeScript. FastAPI accepts operator actions, SQLite records state and audit evidence, and a host worker pins source and orchestrates model calls and isolated verification. A deterministic router chooses coding only, coding plus grounded review, or planning plus coding and grounded review. Required review can resume from a verified checkpoint. The release targets trusted operators and controlled repositories.

[Architecture](../ARCHITECTURE.md) · [Evaluation](BENCHMARK_SUMMARY.md) · [Demonstration](DEMO_SCRIPT.md)
