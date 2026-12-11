# Security

Report suspected vulnerabilities privately to the maintainer with affected files and observed impact.

The host worker owns credentials and publication. Verification uses fixed command arguments, a read-only Docker root filesystem and source mount, no network, no capabilities, a non-root user, and resource limits. Docker shares a kernel with the host. Use a dedicated disposable Docker host for untrusted repositories.

The host holds expected demo and benchmark responses. Candidate probes and regression tests still run beside candidate Python and can be influenced by it. Repository text, model output and command logs remain untrusted. Selected source files, issue text and command output may be sent to configured model providers. This local release uses a shared operator token. Keep the API on loopback and restrict database access.

See the [threat model](docs/THREAT_MODEL.md), [sandbox controls](docs/SANDBOX_SECURITY.md), [Gateway budget limits](docs/GATEWAY_INTEGRATION.md), and [controlled failure review](docs/FAILURE_LEARNING.md).
