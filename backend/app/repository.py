import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[2]
SAFE_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}\Z")
PROTECTED = {"tests", "test", "checks", "scripts", "policies", "benchmarks", "migrations"}
WINDOWS_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])\Z", re.IGNORECASE)
SECRET_NAMES = {"credentials", "secrets", "secret", "id_rsa", "id_ed25519"}


def safe_path(path):
    parts = path.split("/")
    return (len(path) <= 240 and all(SAFE_PART.fullmatch(part) for part in parts)
            and not any(part.endswith(".") or WINDOWS_RESERVED.fullmatch(part.split(".")[0])
                        or part.split(".")[0].lower() in SECRET_NAMES for part in parts)
            and not path.lower().endswith((".key", ".pem", ".pfx")))


def editable(path):
    item = PurePosixPath(path.lower())
    return (safe_path(path) and item.suffix == ".py" and not PROTECTED.intersection(item.parts)
            and not item.name.startswith("test_") and not item.name.endswith("_test.py")
            and item.name not in {"conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py"})


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def app_token():
    app_id = os.getenv("GITHUB_APP_ID")
    key = os.getenv("GITHUB_APP_PRIVATE_KEY")
    installation = os.getenv("GITHUB_INSTALLATION_ID")
    if not all((app_id, key, installation)):
        return os.getenv("GITHUB_TOKEN")
    if not installation.isdecimal():
        raise ValueError("Invalid GitHub installation ID.")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    def encode(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    timestamp = int(time.time())
    header = encode(b'{"alg":"RS256","typ":"JWT"}')
    payload = encode(json.dumps({"iss": app_id, "iat": timestamp - 30, "exp": timestamp + 540}).encode())
    unsigned = header + b"." + payload
    private_key = serialization.load_pem_private_key(key.replace("\\n", "\n").encode(), password=None)
    signature = encode(private_key.sign(unsigned, padding.PKCS1v15(), hashes.SHA256()))
    jwt = (unsigned + b"." + signature).decode()
    response = httpx.post(f"https://api.github.com/app/installations/{installation}/access_tokens",
                          headers={"Authorization": f"Bearer {jwt}"}, timeout=15)
    if response.status_code != 201:
        raise ValueError(f"GitHub App authentication failed (HTTP {response.status_code}).")
    return response.json()["token"]


class GitHub:
    def __init__(self, repo):
        self.repo = repo
        token = app_token()
        self.headers = {"Accept": "application/vnd.github+json"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    def call(self, method, path="", *, params=None, data=None, missing=False):
        response = httpx.request(method, f"https://api.github.com/repos/{self.repo}{path}",
                                 params=params, json=data, headers=self.headers, timeout=15)
        if missing and response.status_code == 404:
            return None
        if not response.is_success:
            raise ValueError(f"GitHub request failed (HTTP {response.status_code}).")
        return response.json()

    def snapshot(self, branch, pin=None):
        commit = self.call("GET", "/git/commits/" + quote(pin, safe="")) if pin else None
        if commit is None:
            head = self.call("GET", "/git/ref/heads/" + quote(branch, safe="/"))
            commit = self.call("GET", "/git/commits/" + head["object"]["sha"])
        tree = self.call("GET", "/git/trees/" + commit["tree"]["sha"], params={"recursive": 1})
        blobs = [item for item in tree["tree"] if item["type"] != "tree"]
        if tree["truncated"] or len(blobs) > 100 or sum(item.get("size", 0) for item in blobs) > 450000:
            raise ValueError("Repository exceeds the supported snapshot limits.")
        files = {}
        for item in blobs:
            path = item["path"]
            if not safe_path(path) or item["mode"] not in {"100644", "100755"}:
                continue
            blob = self.call("GET", "/git/blobs/" + item["sha"])
            files[path] = base64.b64decode(blob["content"])
        return commit["sha"], files

    def publish(self, branch, task):
        if "Authorization" not in self.headers:
            raise ValueError("GitHub write credentials are required.")
        ref = "agentforge/" + task["run_id"]
        query = {"head": self.repo.split("/")[0] + ":" + ref, "state": "all"}
        existing = self.call("GET", "/pulls", params=query)
        if existing:
            return self.pr_info(existing[0])
        base = self.call("GET", "/git/commits/" + task["base"])
        base_tree = base["tree"]["sha"]
        original = self.call("GET", "/git/trees/" + base_tree, params={"recursive": 1})
        if original["truncated"]:
            raise ValueError("Cannot validate file modes against a truncated GitHub tree.")
        modes = {item["path"]: item["mode"] for item in original["tree"]
                 if item["type"] == "blob" and item["mode"] in {"100644", "100755"}}
        changes = task["artifact"]["edits"]
        if any(item["path"] not in modes for item in changes):
            raise ValueError("An approved edit is missing from the pinned GitHub tree.")
        tree_items = [{"path": item["path"], "mode": modes[item["path"]], "type": "blob", "content": item["content"]}
                      for item in changes]
        tree = self.call("POST", "/git/trees", data={"base_tree": base_tree, "tree": tree_items})
        current = self.call("GET", "/git/ref/heads/" + ref, missing=True)
        if current:
            tip = self.call("GET", "/git/commits/" + current["object"]["sha"])
            if tip["tree"]["sha"] != tree["sha"] or [p["sha"] for p in tip["parents"]] != [task["base"]]:
                raise ValueError("Existing publication branch differs from the approved artifact.")
        else:
            commit = self.call("POST", "/git/commits", data={
                "message": "AgentForge: " + task["title"], "tree": tree["sha"], "parents": [task["base"]],
            })
            self.call("POST", "/git/refs", data={"ref": "refs/heads/" + ref, "sha": commit["sha"]})
        artifact = task["artifact"]
        issue = f"Refs #{task['issue']}" if task.get("issue") else "Manual ticket"
        evidence = {
            "specification": task["specification"], "summary": artifact["summary"],
            "files": [entry["path"] for entry in changes], "verification": [
                {k: v for k, v in check.items() if k not in {"stdout", "stderr"}}
                for check in artifact["verification"]
            ], "review": artifact["review"], "approval": task["final_approval"],
            "base": task["base"], "artifact_sha256": task["artifact_digest"],
            "model_usage": artifact["usage"], "duration_seconds": artifact["duration_seconds"],
        }
        body = issue + "\n\nExecution evidence\n\n" + json.dumps(evidence, indent=2)
        try:
            result = self.call("POST", "/pulls", data={
                "title": task["title"], "head": ref, "base": branch, "draft": True, "body": body[:62000],
            })
        except (ValueError, httpx.RequestError):
            existing = self.call("GET", "/pulls", params=query)
            if not existing:
                raise
            result = existing[0]
        return self.pr_info(result)

    @staticmethod
    def pr_info(result):
        return {key: result[key] for key in ("number", "html_url", "state", "draft")}


def snapshot(repo, policy, pin=None):
    if repo != "demo":
        return GitHub(repo).snapshot(policy["branch"], pin)
    source = (ROOT / "demo-repository" / "inventory.py").read_bytes()
    revision = hashlib.sha256(source).hexdigest()
    if pin and pin != revision:
        raise ValueError("Local demonstration source changed after specification.")
    return revision, {"inventory.py": source}

