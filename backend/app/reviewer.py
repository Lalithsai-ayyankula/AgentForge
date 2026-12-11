import ast
import difflib
from typing import Literal

from pydantic import BaseModel, Field

from .adaptive import ADAPTIVE
from .repository import digest

V1 = "agentforge-workflow-v1"
V2 = "agentforge-workflow-v2"
SINGLE = "agentforge-single-agent-v1"
WORKFLOWS = {V1: "standard-multi-stage", V2: "context-aware-multi-stage", SINGLE: "single-agent",
             ADAPTIVE: "adaptive"}
REVIEW_POLICY_VERSION = "source-claims-v2.1"
SOURCE_BYTES = 8000
DIFF_BYTES = 5000
MAX_FILES = 5
BLOCKING = {"critical", "high"}
PROMPT = (
    "Independently review correctness, security, and acceptance coverage. Use the numbered candidate source "
    "and observed check statuses. A passing check is not proof of correctness. Quote exact candidate lines "
    "and identify the applicable acceptance criterion verbatim, or use null for a general concern. "
    "Check current imports, declarations and defaults before alleging they are missing. Use missing_import "
    "only for an imported binding removed from the baseline, default_changed only for a changed default, "
    "unsafe_execution only for direct dynamic execution of request input, or verification_failed "
    "only to claim that a supplied deterministic check failed; use that check's name as symbol. For default_changed use "
    "function.parameter as symbol, or Class.field for annotated model defaults. Use other when the "
    "claim cannot be mechanically checked. Label uncertain findings accordingly. Keep findings concise."
)


class GroundedFinding(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    severity: Literal["critical", "high", "medium", "low", "informational"]
    category: Literal["functional", "security", "contract", "style", "improvement"]
    claim: Literal["missing_import", "default_changed", "unsafe_execution", "verification_failed", "other"]
    symbol: str | None
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    explanation: str
    evidence: str = Field(min_length=1, max_length=600)
    acceptance_criterion: str | None
    expected: str
    observed: str
    confidence: Literal["low", "medium", "high"]
    fix: str
    independently_verifiable: bool


class GroundedReview(BaseModel):
    summary: str
    findings: list[GroundedFinding] = Field(max_length=12)


def parse(raw):
    try:
        return ast.parse(raw)
    except (SyntaxError, ValueError):
        return None


def short(raw, limit):
    return raw.encode()[:limit].decode(errors="ignore")


def source_context(original, files, allowed):
    paths = [path for path in sorted(allowed) if files[path] != original[path]]
    changed_names = set()
    ranges = {}
    for path in paths:
        before = original[path].decode().splitlines()
        after = files[path].decode().splitlines()
        changed = set()
        for op, _, _, start, end in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
            if op != "equal":
                changed.update(range(max(1, start + 1), max(start + 2, end + 1)))
        tree = parse(files[path])
        priority = []
        if tree:
            priority.extend((node.lineno, node.end_lineno) for node in tree.body
                            if isinstance(node, (ast.Import, ast.ImportFrom)))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and any(
                    node.lineno <= line <= node.end_lineno for line in changed
                ):
                    changed_names.add(node.name)
                    priority.append((node.lineno, node.end_lineno))
        ranges[path] = priority + [(max(1, line - 5), line + 5) for line in sorted(changed)]
    for path in sorted(set(allowed) - set(paths)):
        tree = parse(files[path])
        callers = [] if tree is None else [
            (node.lineno, node.end_lineno) for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(isinstance(call, ast.Call) and (
                isinstance(call.func, ast.Name) and call.func.id in changed_names
                or isinstance(call.func, ast.Attribute) and call.func.attr in changed_names
            ) for call in ast.walk(node))
        ]
        if callers:
            paths.append(path)
            ranges[path] = callers
    result = {}
    remaining = SOURCE_BYTES
    for path in paths[:MAX_FILES]:
        lines = files[path].decode().splitlines()
        per_file = min(remaining, 3600)
        spans = [(1, len(lines))] if len(files[path]) < per_file * .75 else ranges[path]
        chosen = {}
        for start, end in spans:
            for number in range(start, min(len(lines), end) + 1):
                if number not in chosen:
                    line = short(lines[number - 1], 450)
                    size = len(line.encode()) + 12
                    if size <= per_file and size <= remaining:
                        chosen[number] = line
                        remaining -= size
                        per_file -= size
        result[path] = [{"line": number, "text": chosen[number]} for number in sorted(chosen)]
    return result


def import_names(tree):
    return {item.asname or (item.name.split(".")[0] if isinstance(node, ast.Import) else item.name)
            for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)) for item in node.names}


def defaults(tree):
    entries = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            positional = node.args.posonlyargs + node.args.args
            ordered = list(zip(positional[-len(node.args.defaults):], node.args.defaults, strict=True)) if node.args.defaults else []
            pairs = ordered + list(zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True))
            entries.update({node.name + "." + arg.arg: ast.dump(value) for arg, value in pairs if value is not None})
        if isinstance(node, ast.ClassDef):
            entries.update({node.name + "." + field.target.id: ast.dump(field.value) for field in node.body
                            if isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)
                            and field.value is not None})
    return entries


def risky_lines(tree):
    """Narrow static check for newly introduced dynamic evaluation of endpoint arguments."""
    sites = {}
    module_bindings = import_names(tree) | {
        node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    } | {target.id for node in tree.body if isinstance(node, ast.Assign)
         for target in node.targets if isinstance(target, ast.Name)}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not any(
            isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr in {"get", "post", "put", "patch", "delete", "api_route"}
            for decorator in node.decorator_list
        ):
            continue
        parameters = node.args.args + node.args.posonlyargs + node.args.kwonlyargs
        args = {arg.arg for arg in parameters if isinstance(arg.annotation, ast.Name) and arg.annotation.id == "str"}
        names = {arg.arg for arg in parameters}
        rebound = {item.id for item in ast.walk(node)
                   if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)}
        for call in ast.walk(node):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in {"eval", "exec"} and call.func.id not in names | rebound | module_bindings
                    and call.args and isinstance(call.args[0], ast.Name) and call.args[0].id in args - rebound):
                sites[call.lineno] = (node.name, ast.dump(call))
    return sites


def assess_finding(finding, original, files, allowed, criteria, checks):
    path = finding["path"]
    start, end = finding["start_line"], finding["end_line"]
    if finding["category"] in {"style", "improvement"} and finding["severity"] not in BLOCKING:
        return "INFORMATIONAL", "Nonblocking suggestion."
    if path not in allowed:
        return "UNVERIFIED", "File is outside the supplied review scope."
    lines = files[path].decode().splitlines()
    if not 1 <= start <= end <= len(lines) or end - start > 40:
        return "UNVERIFIED", "Line range does not identify a bounded candidate excerpt."
    excerpt = "\n".join(lines[start - 1:end])
    if not finding["evidence"].strip() or finding["evidence"].strip() not in excerpt:
        return "UNVERIFIED", "Quoted evidence does not occur at the claimed location."
    before, after = parse(original[path]), parse(files[path])
    if before is None or after is None:
        return "UNVERIFIED", "Source could not be parsed."
    symbol = finding["symbol"]
    if finding["claim"] == "verification_failed":
        actual = {item["check"]: item["status"] for item in checks}.get(symbol)
        if actual == "passed":
            return "CONTRADICTED", "The named deterministic check passed on this exact candidate."
    if finding["claim"] == "missing_import" and symbol:
        if symbol in import_names(after):
            return "CONTRADICTED", "The claimed import binding is present in the candidate."
        bound_anywhere = any(
            isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == symbol
            or isinstance(node, ast.arg) and node.arg == symbol
            or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol
            or isinstance(node, ast.alias) and (node.asname or node.name.split(".")[0]) == symbol
            for node in ast.walk(after)
        )
        if symbol in import_names(before) and not bound_anywhere and any(
            isinstance(node, ast.Name) and node.id == symbol and isinstance(node.ctx, ast.Load)
            and start <= node.lineno <= end for node in ast.walk(after)
        ):
            return "CONFIRMED", "The previously imported binding was removed and is still used."
    if finding["claim"] == "default_changed":
        old, new = defaults(before), defaults(after)
        if symbol in old and old[symbol] == new.get(symbol):
            return "CONTRADICTED", "The declared default is unchanged from the baseline."
        if (symbol in old and new.get(symbol) != old[symbol] and finding.get("acceptance_criterion") in criteria
                and "default" in finding["acceptance_criterion"].lower()):
            return "CONFIRMED", "The declared default changed despite an approved default-preservation criterion."
    if finding["claim"] == "unsafe_execution":
        existing = set(risky_lines(before).values())
        if any(start <= line <= end and item not in existing for line, item in risky_lines(after).items()):
            return "CONFIRMED", "New direct dynamic evaluation of an unmodified endpoint input."
    return "UNVERIFIED", "The supplied checks and supported static rules do not establish this claim."


def assess_review(review, original, files, allowed, criteria, checks=()):
    findings = []
    for index, item in enumerate(review["findings"], 1):
        state, reason = assess_finding(item, original, files, allowed, criteria, checks)
        identity = [item["path"], item["category"], item["claim"], item["symbol"]]
        if item["claim"] == "other":
            identity.append(item["evidence"])
        findings.append({**item, "id": f"finding-{index}", "line": item["start_line"],
                         "validation": state, "validation_reason": reason, "fingerprint": digest(identity)})
    return {**review, "findings": findings, "policy_version": REVIEW_POLICY_VERSION}


def check_summaries(checks):
    summaries = []
    for check in checks:
        command = check.get("command", ["verification"])
        name = command[command.index("-m") + 1] if "-m" in command else command[0]
        summaries.append({"check": name, "status": check["status"], "exit_code": check.get("exit_code")})
    return summaries

