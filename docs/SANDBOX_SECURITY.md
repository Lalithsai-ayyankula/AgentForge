# Sandbox and evaluator security

The worker materializes regular byte content into a fresh temporary workspace. It rejects traversal, unsafe path components, reserved Windows device names, and path collisions. Candidate verification runs as UID and GID 65534 with a read-only root and source mount, an isolated network namespace, zero Linux capabilities, no-new-privileges, and caps on CPU, memory, processes, and open files. Core dumps are disabled. Output collection is bounded and known credentials are redacted before results are recorded. Cancellation and deadlines terminate the active Docker client and request container removal.

The demo runs a request probe in Docker and scores its response on the host as `demo-host-scoring-v2`. The previous protected script remains available for historical reproduction. The benchmark scores expected responses on the host using its existing acceptance definitions. The protected probe receives only policy-selected application files and request inputs. Expected responses, fixture labels and reference patches stay outside that mount. The new benchmark evidence records candidate and evaluator hashes as `protected-http-host-scoring-v2`. Keep those results separate from historical comparisons.

Repository regression tests and the indexed lookup instrumentation retain their historical in-process behavior. Application regression checks can include repository test files and other files needed by the pinned snapshot. Candidate stdout and HTTP responses are untrusted inputs. Host scoring keeps expected results out of the candidate mount, while probe integrity still depends on the controlled-candidate assumption. A separate authenticated black-box evaluator and stronger hostile-code isolation remain future work.

To reproduce the checks from the repository root:

```powershell
$env:PYTHONPATH = '.deps'
$env:AGENTFORGE_DOCKER_SECURITY_TESTS = '1'
python -m pytest backend/tests/test_phase7.py -q
python -m benchmarks.validate --concurrency 3 --output benchmarks/results/phase7-reproduction.json
```
