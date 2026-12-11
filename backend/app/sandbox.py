import json
import os
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .repository import safe_path
from .secrets import redact

OUTPUT_LIMIT = 16000
# Docker mounts this private temporary filesystem inside the isolated container.
CONTAINER_TMPFS = "/tmp:rw,noexec,nosuid,nodev,size=64m"  # nosec B108


def drain(stream, buffer):
    with stream:
        while chunk := stream.read(8192):
            buffer.extend(chunk[:max(0, OUTPUT_LIMIT - len(buffer))])


BANDIT = ["python", "-I", "-m", "bandit", "-q", "-r", "/src"]
PYTEST = ["python", "-I", "-m", "pytest", "-c", "/dev/null", "-p", "no:cacheprovider", "-q"]
DEMO_EXPECTED = [
    {"items": ["keyboard", "monitor"], "total": 4},
    {"items": ["mouse", "webcam"], "total": 4},
    {"items": [], "total": 4},
]
DEMO_PROBE = """import json, sys
from fastapi.testclient import TestClient
sys.path.insert(0, '/src')
from inventory import app
with TestClient(app) as client:
    print(json.dumps([client.get('/items', params=query).json()
                      for query in ({}, {'offset': 2}, {'offset': 10})]))
"""


def run_command(root, command, timeout, demo=False, *, cancelled=lambda: False):
    if demo or command[:2] != ["python", "-I"]:
        raise ValueError("Sandbox requires trusted isolated Python commands and source-only mounts.")
    container = "agentforge-" + uuid.uuid4().hex
    args = [
        "docker", "run", "--rm", "--pull=never", "--name", container,
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=65534:65534", "--pids-limit=64",
        "--memory", os.getenv("SANDBOX_MEMORY_LIMIT", "1g"),
        "--ulimit", "nofile=256:256", "--ulimit", "core=0:0",
        "--cpus", os.getenv("SANDBOX_CPU_LIMIT", "1"),
        "--tmpfs", CONTAINER_TMPFS,
        "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
        "--mount", f"type=bind,source={root},target=/src,readonly",
        "--workdir", "/src",
    ]
    if run_id := os.getenv("AGENTFORGE_BENCHMARK_RUN"):
        args.extend(["--label", f"agentforge.benchmark={run_id}"])
    args.extend([os.getenv("SANDBOX_IMAGE", "agentforge-python:local"), *command])
    start = time.monotonic()
    stdout, stderr = bytearray(), bytearray()
    code = None
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            readers = [threading.Thread(target=drain, args=(process.stdout, stdout)),
                       threading.Thread(target=drain, args=(process.stderr, stderr))]
            for reader in readers:
                reader.start()
            try:
                deadline = start + timeout
                interrupted = False
                while not cancelled() and (remaining := deadline - time.monotonic()) > 0:
                    try:
                        code = process.wait(timeout=min(0.25, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if code is None:
                    interrupted = cancelled()
                    process.kill()
                    process.wait()
                status = ("cancelled" if interrupted else "timed_out" if code is None else
                          "passed" if code == 0 else "environment_error" if code in {125, 126, 127, 137}
                          else "inconclusive" if code == 5 and "pytest" in command else "failed")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                for reader in readers:
                    reader.join()
    except OSError:
        status = "environment_error"
        stderr.extend(b"Docker executable could not be started.")
    finally:
        if code is None or code in {125, 126, 127, 137}:
            try:
                subprocess.run(["docker", "rm", "-f", container], capture_output=True, timeout=10, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
    return {"command": command, "status": status, "exit_code": code,
            "stdout": redact(stdout.decode(errors="replace")), "stderr": redact(stderr.decode(errors="replace")),
            "duration_seconds": round(time.monotonic() - start, 3)}


@contextmanager
def materialize(files):
    with tempfile.TemporaryDirectory(prefix="agentforge-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        seen = set()
        for name, content in files.items():
            if not safe_path(name) or name.casefold() in seen or not isinstance(content, bytes):
                raise ValueError("Unsafe or colliding sandbox source path.")
            seen.add(name.casefold())
            destination = root / name
            if not destination.resolve().is_relative_to(root.resolve()):
                raise ValueError("Sandbox source path escapes the workspace.")
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            destination.write_bytes(content)
            destination.chmod(0o644)
        yield root


def verify(files, demo, cancelled=lambda: False):
    timeout = int(os.getenv("SANDBOX_TIMEOUT_SECONDS", "120"))
    commands = [BANDIT, ["python", "-I", "-c", DEMO_PROBE] if demo else PYTEST]
    with materialize(files) as root:
        results = []
        for command in commands:
            if cancelled():
                break
            result = run_command(root, command, timeout, cancelled=cancelled)
            if command[-1] == DEMO_PROBE:
                result["command"] = ["protected_demo_oracle"]
                result["evaluator_version"] = "demo-host-scoring-v2"
                if result["status"] == "passed":
                    try:
                        passed = json.loads(result["stdout"]) == DEMO_EXPECTED
                    except ValueError:
                        passed = False
                    result["status"] = "passed" if passed else "failed"
            results.append(result)
        return results
