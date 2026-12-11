import hashlib
import os
import re
import subprocess
from contextlib import contextmanager

from .evaluator_assets import validate_task


def docker(args, timeout=15):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


@contextmanager
def sandbox_image(image):
    previous = os.environ.get("SANDBOX_IMAGE")
    os.environ["SANDBOX_IMAGE"] = image
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("SANDBOX_IMAGE", None)
        else:
            os.environ["SANDBOX_IMAGE"] = previous


def check_campaign(tasks):
    from .run import KEY_BY_PROVIDER, ROOT, restore_baseline

    for task in tasks:
        provider = task["model"]["provider"]
        # The selected model is injected into each child by prepare().
        present = bool(os.getenv(KEY_BY_PROVIDER[provider]))
        if not present or (provider == "gateway" and not os.getenv("LLM_BASE_URL")):
            raise ValueError(f"Missing configuration for provider {provider}.")
        if not task["model"]["name"]:
            raise ValueError(f"Missing model for provider {provider}.")
    if docker(["info", "--format", "{{.ServerVersion}}"]) in {None, ""}:
        raise ValueError("Docker daemon is unavailable.")
    images = {}
    checks = {}
    for task in tasks:
        spec = task["sandbox_image"]
        if spec not in images:
            image_id = docker(["image", "inspect", "--format", "{{.Id}}", spec])
            if not image_id or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
                raise ValueError(f"Required Docker image unavailable: {spec}.")
            images[spec] = image_id
        key = task["id"]
        if key in checks:
            continue
        pinned, files = restore_baseline(task)
        hashes = {path: hashlib.sha256(data).hexdigest() for path, data in files.items()}
        if pinned != task["base"] or hashes != task["snapshot_sha256"]:
            raise ValueError(f"Pinned snapshot did not verify: {key}.")
        with sandbox_image(images[spec]):
            result = validate_task(ROOT, task, files)
        if not result["passed"]:
            raise ValueError(f"Sandbox initialization or evaluator preflight failed: {key}.")
        checks[key] = {"snapshot": pinned, "evaluator": "passed", "image": images[spec]}
    return checks
