# V1.0 release validation

The release candidate targets a single operator or trusted team using authorized, controlled Python repositories. Human specification and artifact approvals remain mandatory. The direct-provider application is the default deployment path, with optional support for a compatible sibling Gateway.

| Validation | Observed result |
| --- | --- |
| AgentForge complete suite with Docker and sibling Gateway | 108 passed |
| Sibling Gateway existing regression suite | 69 passed |
| Fresh Python and npm install | 97 passed, 11 optional Docker and sibling integration tests skipped; frontend build passed |
| Ruff and frontend production build | Passed |
| Docker protected evaluator preflight | 10 of 10 passed |
| Local browser demonstration | Authenticated API, adaptive routing, scripted review, real Docker checks, exact approval, publication rejection, desktop rendering, and mobile overview passed |
| Live strict Gateway coding pilot | 1 of 1 passed. No retries, fallback, or GitHub publication |
| Targeted credential scan | No configured secret or known provider-token pattern matches in the inspected source and benchmark text artifacts |

The local demonstration used actual API and worker orchestration and scripted model responses. The single live Gateway coding request used actual Groq inference and independently passed Bandit and the protected inventory oracle. It did not re-run the complete ticket-to-PR workflow. [Demo evidence](evidence/demo-validation.json) · [Evaluator preflight](evidence/evaluator-preflight.json) · [Live Gateway evidence](evidence/gateway-live.json)

The test client emitted a Starlette deprecation warning. Docker and Gateway verification were run on Windows from the workspace. The POSIX setup is documented but was not validated on a separate host. Historical results remain separate from the new validation and neither small pilot establishes comparative superiority. The benchmark instrumentation is not isolated from arbitrary hostile candidate Python. [Threat model](THREAT_MODEL.md) · [Installation and reproduction](INSTALL.md) · [Benchmark summary](portfolio/BENCHMARK_SUMMARY.md)

## Release checklist

- [x] Validate the authenticated local workflow, protected evaluators, budget controls, browser, and publication gates.
- [x] Verify the optional Gateway with mocked upstream inference and one authorized live request.
- [x] Capture real screenshots and package sanitized benchmark rows and validation evidence.
- [x] Document the controlled-repository security boundary and known limitations.
- [ ] Choose a license and confirm the publishing destination.
- [ ] Review the staged files, then authorize the initial commit, tag, and release actions separately.

GitHub publication remains an operator action. The local AgentForge checkout has no commits or configured remote. See [proposed release commands](../RELEASE_NOTES.md).

Release changes cover the Gateway adapter, budget accounting and status display, local demo, benchmark evidence export, dependency setup, and portfolio documentation. The sibling changes are in its chat and console routes, API schemas, budget ledger, reliability and service modules, and Groq-compatible provider.
