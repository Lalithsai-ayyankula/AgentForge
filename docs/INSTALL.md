# Local installation

V1.0 release validation uses Windows PowerShell with Python 3.11, Node.js 24, Git 2.47, and Docker Desktop in Linux-container mode. The POSIX commands below are for Linux and macOS with a Linux Docker engine or Docker Desktop. Those host setups were not independently validated for this release. Use Node.js 22 or later and npm, Python 3.11, and a running Docker engine.

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
docker build -t agentforge-python:local sandbox-images
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

On a POSIX shell:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
docker build -t agentforge-python:local sandbox-images
test -f .env || cp .env.example .env
```

For direct-provider operation, set `AGENTFORGE_TOKEN` to a generated secret with at least 24 characters. Configure one intended provider key and model, set `LLM_PROVIDER_ORDER`, and use verified provider rates if you want estimated USD limits. Select adaptive execution with `AGENTFORGE_WORKFLOW=agentforge-adaptive-v1`. GitHub write credentials are optional and apply only to authorized publishing. The [environment template](../.env.example) lists the settings.

Start the API and worker in separate terminals. Use the virtual environment's Python for both. SQLite initializes its schema automatically. Start both processes from the same repository and point both at the same `AGENTFORGE_DB`.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:api --host 127.0.0.1 --port 8000
# In the second terminal
.\.venv\Scripts\python.exe -m backend.app.worker
```

Open `http://127.0.0.1:8000` and enter the operator token. The production frontend is served by the API from `frontend/dist`. On POSIX replace the Python executable with `.venv/bin/python`. To run the scripted local demonstration, use `python -m scripts.local_demo` with the environment active and open port 8010. It uses an ephemeral database and token, scripted model outputs, and the actual Docker evaluator.

A clean checkout uses the bundled sanitized historical benchmark summaries in the demonstration. Pass `--portable-evidence` to choose the same summaries even when full local benchmark artifacts exist.

```powershell
$env:AGENTFORGE_DOCKER_SECURITY_TESTS = '1'
python -m pytest -q
python -m ruff check backend benchmarks scripts
npm.cmd --prefix frontend run build
python -m benchmarks.validate --concurrency 3 --output benchmarks/results/local-preflight.json
```

Activate the virtual environment or substitute its interpreter when running the commands above. The model-free preflight requires pinned fixture availability. For benchmark flags and explicit live-provider limits see the [benchmark guide](../benchmarks/README.md).
