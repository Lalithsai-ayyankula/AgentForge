# Implementation plan

1. Establish an authenticated API, repository registry, persistent ticket state and approval audit.
2. Pin source snapshots and generate versioned specifications with bounded repository context.
3. Scope generated edits to operator-approved files. Execute verification in an ephemeral offline Docker container.
4. Record verifier evidence and independent review. Require a second approval for publication.
5. Publish one draft PR per run and show persisted evidence in a responsive dashboard.
6. Add reproducible evaluation inputs and verify available integrations.

The first vertical slice supports small Python repositories and explicit per-repository policies. The trusted worker owns credentials, artifact construction and publication. The sandbox receives only a read-only source snapshot and operates offline. SQLite is the local single-instance baseline while the shared database and queue deployment remain follow-on work.
