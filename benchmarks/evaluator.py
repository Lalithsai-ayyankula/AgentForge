import json
import re
from hashlib import sha256
from pathlib import Path

from backend.app.repository import digest
from backend.app.sandbox import BANDIT, PYTEST, materialize, run_command

PROBE = """import json, sys
from fastapi.testclient import TestClient
sys.path.insert(0, '/src')
from inventory import app
client = TestClient(app)
responses = []
for query in json.loads(sys.argv[1]):
    response = client.get('/items', params=query)
    responses.append({'status': response.status_code, 'body': response.json()})
print(json.dumps(responses))
"""

HTTP_PROBE = """import importlib, json, sys
from fastapi.testclient import TestClient
sys.path.insert(0, '/src')
module = importlib.import_module(sys.argv[1])
responses = []
audit_lookup = sys.argv[3] == 'indexed-lookup'
class LookupAudit(dict):
    scanned = False
    probes = 0
    def items(self):
        self.scanned = True
        return super().items()
    def __iter__(self):
        self.scanned = True
        return super().__iter__()
    def keys(self):
        self.scanned = True
        return super().keys()
    def values(self):
        self.scanned = True
        return super().values()
    def get(self, key, default=None):
        self.probes += 1
        return super().get(key, default)
    def __getitem__(self, key):
        self.probes += 1
        return super().__getitem__(key)
for requests in json.loads(sys.argv[2]):
    module = importlib.reload(module)
    if audit_lookup:
        original = getattr(module, 'ROWS', None)
        if isinstance(original, dict):
            module.ROWS = LookupAudit(original)
    with TestClient(module.app, raise_server_exceptions=False) as client:
        row = []
        for request in requests:
            request = dict(request)
            path = request.pop('path')
            result = client.request(url=path, **request)
            try:
                body = result.json()
            except ValueError:
                body = None
            entry = {'status': result.status_code, 'body': body}
            if audit_lookup:
                entry['indexed'] = isinstance(getattr(module, 'ROWS', None), LookupAudit) and (
                    not module.ROWS.scanned and module.ROWS.probes == 1
                )
            row.append(entry)
        responses.append(row)
print(json.dumps(responses))
"""


def validate_responses(cases, responses, generic):
    if not isinstance(responses, list):
        responses = []
    matches = []
    for index, case in enumerate(cases):
        expected = [step["expect"] for step in case["steps"]] if generic else [
            {"status": case["status"], "body": case["body"]}
        ]
        actual = responses[index] if index < len(responses) else []
        if not generic:
            actual = [actual]
        passed = (isinstance(actual, list) and len(actual) == len(expected)
                  and all(isinstance(value, dict) and all(value.get(k) == v for k, v in rule.items())
                          for value, rule in zip(actual, expected, strict=True)))
        matches.append({"name": case["name"], "passed": passed})
    return matches, len(responses) == len(cases)


def validation_candidate(baseline):
    fixed = baseline["inventory.py"].replace(b"ITEMS[:limit]", b"ITEMS[offset:offset + limit]")
    if fixed == baseline["inventory.py"]:
        raise ValueError("Pinned pagination validation input changed.")
    return {**baseline, "inventory.py": fixed}, {**baseline, "inventory.py": fixed.replace(b"len(ITEMS)", b"0")}


def counts(output):
    matches = {status: int(count) for count, status in
               re.findall(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed)\b", output.splitlines()[-1])}
    return {key: matches.get(key, 0) for key in ("passed", "failed", "skipped")} if matches else None


def verify_candidate(files, task, cases, cancelled):
    results = []
    if task["verification"][:-1] != [BANDIT, PYTEST]:
        raise ValueError("Benchmark verification must use the protected Bandit and pytest commands.")
    candidate_sha = digest({path: sha256(content).hexdigest() for path, content in sorted(files.items())})
    evaluator_sha = digest({"cases": cases, "definition": task,
                            "source": sha256(Path(__file__).read_bytes()).hexdigest()})
    timeout = task["sandbox_timeout_seconds"]
    with materialize(files) as root:
        for command in task["verification"][:-1]:
            if cancelled():
                return results
            check = run_command(root, command, timeout, False)
            if "pytest" in command:
                check["test_counts"] = counts(check["stdout"]) if check["stdout"].strip() else None
                expected = {"passed": task["required_regression_passes"], "failed": 0, "skipped": 0}
                if check["status"] == "passed" and check["test_counts"] != expected:
                    check["status"] = "inconclusive"
            results.append(check)
    if cancelled():
        return results
    # The protected evaluator supplies only requests to the service. Expected
    # responses, case names and comparison logic stay in the trusted process.
    candidate = {path: files[path] for path in task["repository_policy"]["files"]}
    generic = "app_module" in task
    if generic:
        queries = [[step["request"] for step in case["steps"]] for case in cases]
        command = ["python", "-I", "-c", HTTP_PROBE, task["app_module"], json.dumps(queries), task["id"]]
    else:
        command = ["python", "-I", "-c", PROBE, json.dumps([case["query"] for case in cases])]
    with materialize(candidate) as root:
        result = run_command(root, command, timeout, False)
    result["command"] = ["protected_http_oracle", task["id"] if generic else "GET /items"]
    result["evaluator_version"] = "protected-http-host-scoring-v2"
    result["evaluator_sha256"] = evaluator_sha
    result["candidate_sha256"] = candidate_sha
    if result["status"] == "passed":
        try:
            responses = json.loads(result["stdout"])
        except ValueError:
            responses = []
        matches, shape_matches = validate_responses(cases, responses, generic)
        if task["id"] == "cart-discount":
            changed_both = all(sha256(candidate[path]).hexdigest() != task["snapshot_sha256"][path]
                               for path in task["repository_policy"]["files"])
            matches.append({"name": "cross_module_change", "passed": changed_both})
        passed = sum(item["passed"] for item in matches)
        result["cases"] = matches
        result["test_counts"] = {"passed": passed, "failed": len(matches) - passed, "skipped": 0}
        if passed != len(matches) or not shape_matches:
            result["status"] = "failed"
    results.append(result)
    return results


def load_cases(root, definition):
    path = (root / definition["protected_tests"]).resolve()
    if not path.is_relative_to((root / "protected_tests").resolve()):
        raise ValueError("Protected cases must be inside the benchmark's trusted directory.")
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw or not all(
        isinstance(case, dict) and isinstance(case.get("name"), str) for case in raw
    ):
        raise ValueError("Protected case definitions require a nonempty list of named cases.")
    for case in raw:
        if "app_module" in definition:
            if not case.get("steps") or not all(
                set(step) == {"request", "expect"}
                and step["request"].get("method") in {"GET", "POST", "PUT", "PATCH", "DELETE"}
                and step["request"].get("path", "").startswith("/")
                and isinstance(step["expect"].get("status"), int)
                for step in case["steps"]
            ):
                raise ValueError("Invalid protected HTTP scenario.")
        elif not isinstance(case.get("query"), dict) or not isinstance(case.get("status"), int) or "body" not in case:
            raise ValueError("Invalid pagination case.")
    return raw

