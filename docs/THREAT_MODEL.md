# AgentForge threat model

The operator, local worker, SQLite database, Docker configuration, pinned evaluator assets, and configured GitHub and model endpoints are trusted. Tickets, issue text, repository content, model output, candidate HTTP responses, and process logs can be adversarial. The shared local operator token provides one authority boundary. Keep the API on loopback and restrict database, Docker, and credential access to that operator.

| Boundary | Control | Residual exposure |
| --- | --- | --- |
| Repository and model input | Trusted instructions in the system message, bounded source context, known credential redaction, schema-validated results | Encoded or unknown credentials and untrusted instructions can survive redaction or influence the model. |
| Model output and change application | Approved snapshot, protected paths, bounded Python edits, fixed verification commands | Valid scoped Python can still behave unsafely or be incorrect. |
| Candidate execution and evidence | Source-only mounts, host-side scoring, tracked hashes, resource limits | The instrumentation probe and repository tests share a process with candidate Python. Candidate code controls its HTTP responses and can interfere with instrumentation and process output. |
| Publication | Separate operator approvals and exact digests, optimistic worker state, deterministic PR branch, host-owned credentials | A compromised operator, database, Docker daemon, or GitHub credential defeats these controls. |

Treat suspicious execution as an incident. Stop dispatch, retain local events and hashes, isolate the Docker host if indicated, and revoke affected credentials. Use a dedicated disposable host for higher-risk repositories. The current release supports controlled candidates and assumes a trusted host. It has no independent hostile-workload isolation certification.
