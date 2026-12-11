import hashlib
import os
import subprocess
from datetime import UTC, datetime

from . import reviewer
from .repository import ROOT, digest


def evaluator():
    image = os.getenv("SANDBOX_IMAGE", "agentforge-python:local")
    try:
        inspection = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", image],
            capture_output=True, text=True, timeout=8, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    image_id = inspection.stdout.strip()
    if not image_id.startswith("sha256:"):
        return None
    files = [ROOT / "backend/app/sandbox.py", ROOT / "backend/app/reviewer.py"]
    files.extend(path for path in (ROOT / "checks").rglob("*.py") if path.is_file())
    return digest({
        "image": image_id,
        "files": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted(files)},
        "memory": os.getenv("SANDBOX_MEMORY_LIMIT", "1g"),
        "cpu": os.getenv("SANDBOX_CPU_LIMIT", "1"),
        "review_policy": reviewer.REVIEW_POLICY_VERSION,
    })


def source_hashes(files):
    return {path: hashlib.sha256(content).hexdigest() for path, content in sorted(files.items())}


def provenance(task, identity, router):
    return {
        "run_id": task.get("run_id"), "approval": task["spec_approval"]["digest"],
        "evaluator": identity, "verified_at": datetime.now(UTC).isoformat(),
        "tokens": getattr(router, "tokens", 0), "cost": getattr(router, "cost", 0),
    }


def validate(task, checkpoint, files, patch):
    metadata = checkpoint.get("recovery") or {}
    identity = evaluator()
    if (checkpoint.get("digest") != digest({k: v for k, v in checkpoint.items() if k != "digest"})
            or not identity or metadata.get("evaluator") != identity
            or not task.get("run_id") or metadata.get("run_id") != task["run_id"]
            or metadata.get("approval") != task["spec_approval"]["digest"]
            or source_hashes(files) != checkpoint["source_sha256"] or patch != checkpoint["diff"]
            or not checkpoint["verification"]
            or any(check["status"] != "passed" for check in checkpoint["verification"])
            or checkpoint["review"] is not None):
        raise ValueError("Verified checkpoint evidence has changed or cannot be authenticated.")
    age = (datetime.now(UTC) - datetime.fromisoformat(metadata["verified_at"])).total_seconds()
    if not 0 <= age <= 86400:
        raise ValueError("Verified checkpoint has expired.")
    return metadata
