import difflib
import logging
import os
import time

import httpx

from . import adaptive, recovery, reviewer, schemas
from .llm import ModelUnavailable, Router
from .repository import GitHub, digest, editable, snapshot
from .sandbox import verify
from .secrets import redact
from .store import Conflict

ACTIVE = {"spec_queued": "spec_running", "execution_queued": "executing", "publish_queued": "publishing",
          "review_queued": "reviewing"}
LOGGER = logging.getLogger(__name__)


def context(files, allowed):
    result = {}
    remaining = 14000
    for path in sorted(set(allowed) & files.keys()):
        content = files[path].decode("utf-8", errors="replace")
        excerpt = content[:min(5000, remaining)]
        if excerpt:
            result[path] = excerpt
            remaining -= len(excerpt)
    return result


def apply_changes(original, edits, allowed):
    result = original.copy()
    seen = set()
    for edit in edits:
        path = edit["path"]
        if not editable(path) or path not in allowed or path not in original or path in seen:
            raise ValueError("Proposed edit is outside the approved Python source scope.")
        if path not in original or b"\x00" in original[path]:
            raise ValueError("Proposed edit targets an unsupported file.")
        try:
            original[path].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Proposed edit targets a non-UTF-8 file.") from exc
        if redact(edit["content"]) != edit["content"]:
            raise ValueError("Proposed edit contains credential material.")
        result[path] = edit["content"].encode()
        seen.add(path)
    return result


def make_diff(original, files):
    sections = []
    for path in sorted(original):
        if original[path] == files[path]:
            continue
        before = original[path].decode().splitlines()
        after = files[path].decode().splitlines()
        sections.extend(difflib.unified_diff(before, after, "a/" + path, "b/" + path, lineterm=""))
        if before == after:
            sections.append(f"{path}: line endings changed")
    return "\n".join(sections)


def process(store, task, *, load_snapshot=None, verify_candidate=None, router=None):
    task_id = task["id"]
    queued = task["status"]
    active = ACTIVE[queued]
    try:
        store.transition(task_id, {queued}, active, version=task["updated"])
    except Conflict:
        return

    def record(stage, data):
        store.record(task_id, active, stage, data)

    def finish(status, changes=None, evidence=None):
        if escalation:
            began, cost = escalation
            record("workflow_escalation_result", {
                "status": status, "additional_seconds": round(time.monotonic() - began, 3),
                "additional_estimated_usd": round(getattr(router, "cost", 0) - cost, 8),
            })
        return store.transition(task_id, {active}, status, changes, evidence)

    if router is None:
        router = Router(record)
    else:
        router.record = record
    started = time.monotonic()
    checkpoint = None
    routing = escalation = None
    review_pending = False
    try:
        version = task.get("workflow_version") or os.getenv("AGENTFORGE_WORKFLOW", reviewer.V1)
        if version not in reviewer.WORKFLOWS:
            raise ValueError("Unknown AgentForge workflow version.")
        repo = task["repository"]
        policy = store.repository(repo)
        if queued == "publish_queued":
            stored = task["artifact"]
            if digest(stored) != task["final_approval"]["digest"]:
                raise ValueError("The approved artifact digest differs from stored evidence.")
            published = GitHub(repo).publish(policy["branch"], task)
            finish("published", {"pull_request": published}, published)
            return
        base, original = (load_snapshot or snapshot)(repo, policy, task.get("base"))
        allowed = [path for path in policy["files"] if path in original and editable(path)]
        if not allowed:
            raise ValueError("No configured editable files exist at the pinned source snapshot.")
        excerpt = context(original, allowed)
        ticket = {key: task.get(key) for key in ("title", "description", "issue", "revision_feedback")}
        if queued == "spec_queued":
            analysis = router.generate("analysis", "Summarize the repository and relevant tests and files.",
                                       {"paths": sorted(original), "source": excerpt}, schemas.Analysis)
            spec = router.generate("specification", "Write a verifiable specification and flag ambiguity.",
                                   {"ticket": ticket, "analysis": analysis, "allowed": allowed,
                                    "previous_specification": task.get("specification")}, schemas.Specification)
            version = task.get("spec_version", 0) + 1
            spec_digest = digest({"base": base, "version": version, "specification": spec})
            finish("awaiting_specification", {"base": base, "specification": spec, "spec_version": version,
                                              "spec_digest": spec_digest, "analysis": analysis},
                   {"version": version, "digest": spec_digest, "specification": spec})
            return
        if task["spec_approval"]["digest"] != digest({
            "base": base, "version": task["spec_version"], "specification": task["specification"],
        }):
            raise ValueError("Approved specification digest differs from stored specification.")
        spec = task["specification"]
        scope = sorted(set(allowed) & set(spec["relevant_files"]))
        if not scope:
            raise ValueError("Specification has no editable files within the repository policy.")
        persistent = not verify_candidate and bool(task.get("run_id"))
        approved_scope = scope.copy()

        def plan_work():
            result = router.generate("planning", "Plan the approved work using only scoped files.",
                                     {"specification": spec, "scope": approved_scope}, schemas.Plan)
            narrowed = sorted(set(approved_scope) & set(result["files"]))
            if not narrowed:
                raise ValueError("Plan has no files within the approved source scope.")
            record("implementation_plan", result)
            return result, narrowed

        def grounded(files, patch, checks):
            supplied = reviewer.source_context(original, files, allowed)
            record("review_context", {"policy_version": reviewer.REVIEW_POLICY_VERSION,
                                      "files": sorted(supplied), "source_byte_budget": reviewer.SOURCE_BYTES,
                                      "diff_byte_budget": reviewer.DIFF_BYTES})
            observations = reviewer.check_summaries(checks)
            result = router.generate("review", reviewer.PROMPT, {
                "specification": spec, "diff": reviewer.short(patch, reviewer.DIFF_BYTES),
                "candidate_source": supplied, "verification": observations,
                "conventions": (task.get("analysis") or {}).get("summary", "")[:900],
            }, reviewer.GroundedReview)
            return reviewer.assess_review(result, original, files, supplied,
                                          spec["acceptance_criteria"], observations)

        if queued == "review_queued":
            checkpoint = task["verified_checkpoint"]
            files = apply_changes(original, checkpoint["edits"], scope)
            metadata = recovery.validate(task, checkpoint, files, make_diff(original, files))
            accounting = task.get("review_accounting") or metadata
            router.tokens, router.cost = accounting["tokens"], accounting["cost"]
            router.usage = list(accounting.get("usage", checkpoint["usage"]))
            record("checkpoint_recovery", {"digest": checkpoint["digest"]})
            review_pending = True
            review = grounded(files, checkpoint["diff"], checkpoint["verification"])
            review_pending = False
            record("review", review)
            if any(f["severity"] in reviewer.BLOCKING and f["validation"] in {"CONFIRMED", "UNVERIFIED"}
                   for f in review["findings"]):
                finish("review_required", {"error": "Blocking findings require independent resolution."})
                return
            artifact = {key: checkpoint[key] for key in ("summary", "edits", "diff", "verification", "attempts")}
            artifact.update(review=review, usage=list(router.usage),
                            duration_seconds=round(checkpoint["duration_seconds"] + time.monotonic() - started, 3))
            if checkpoint.get("routing"):
                artifact["routing"] = checkpoint["routing"]
            fingerprint = digest(artifact)
            finish("awaiting_final_approval", {"artifact": artifact, "artifact_digest": fingerprint, "error": None},
                   {"digest": fingerprint, "attempts": artifact["attempts"]})
            return

        plan = None
        selective = False
        if version == adaptive.ADAPTIVE:
            decision = adaptive.decide(spec, scope, context(original, scope),
                                       bool(verify_candidate or repo == "demo" or any(
                                           path.startswith("tests/") or path.rsplit("/", 1)[-1].startswith("test_")
                                           for path in original
                                       )), router)
            routing = decision.model_dump(mode="json")
            record("workflow_routing", routing)
            if decision.available_tokens <= decision.minimum_output_tokens:
                record("model_budget", {"stage": "workflow_routing", "reason": "insufficient_stage_capacity"})
                raise ModelUnavailable("Routing budget cannot cover the selected execution path.")
            selective = decision.workflow == "selective_review"
            version = reviewer.SINGLE if decision.workflow == "fast" else reviewer.V2
        if version != reviewer.SINGLE and not selective:
            plan, scope = plan_work()

        def promote(trigger, attempt):
            nonlocal escalation, version, plan, scope, selective
            if not routing or escalation or routing["workflow"] == "full" or attempt > task["max_retries"]:
                return False
            escalation = (time.monotonic(), getattr(router, "cost", 0))
            record("workflow_escalation", {"trigger": trigger, "from": routing["workflow"], "to": "full",
                                           "attempt": attempt})
            version, selective = reviewer.V2, False
            plan, scope = plan_work()
            return True

        correction = None
        checkpoint_files = None
        source = original
        seen_claims = set()

        def accept(artifact):
            fingerprint = digest(artifact)
            finish("awaiting_final_approval", {"artifact": artifact, "artifact_digest": fingerprint},
                   {"digest": fingerprint, "attempts": artifact["attempts"]})

        def escalate(reason, saved):
            finish("review_required", {"error": reason, "verified_checkpoint": saved},
                   {"reason": reason, "checkpoint_digest": saved["digest"]})

        for attempt in range(1, task["max_retries"] + 2):
            record("coding", {"attempt": attempt, "files": scope})
            changes = router.generate("coding", "Return complete replacement contents for changed files only.",
                                      {"specification": spec, "plan": plan, "scope": scope,
                                       "source": context(source, scope), "correction": correction}, schemas.Changes)
            try:
                files = apply_changes(source, changes["edits"], scope)
            except ValueError as exc:
                if str(exc) == "Proposed edit is outside the approved Python source scope.":
                    record("scope_violation", {"attempt": attempt})
                if str(exc) == "Proposed edit contains credential material.":
                    record("security_violation", {"attempt": attempt, "kind": "credential_material"})
                    raise
                if promote("scope_violation", attempt):
                    correction = {"instruction": "Edit approved existing Python source files only."}
                    continue
                raise
            if version != reviewer.V1:
                changes["edits"] = [{"path": path, "content": files[path].decode()}
                                    for path in scope if files[path] != original[path]]
            patch = make_diff(original, files)
            if not patch:
                raise ValueError("The coding stage returned no source changes.")
            if routing and not escalation and routing["workflow"] != "full":
                trigger = adaptive.discovered_risk(patch)
                if trigger:
                    if not promote(trigger, attempt):
                        raise ValueError("The candidate requires full verification and has no correction attempts left.")
                    correction = {"instruction": "Address the expanded review requirement within the approved scope."}
                    continue
            if verify_candidate:
                record("candidate_patch", {"attempt": attempt, "patch": patch})
            record("source_changes", {"attempt": attempt, "files": [
                {"path": item["path"], "sha256": digest(item["content"])} for item in changes["edits"]
            ]})
            record("verification_started", {"attempt": attempt})
            def cancelled():
                return store.get(task_id)["status"] != active
            identity = recovery.evaluator() if persistent and version == reviewer.V2 else None
            checks = (verify_candidate(files, cancelled) if verify_candidate else
                      verify(files, repo == "demo", cancelled))
            record("verification", {"attempt": attempt, "checks": checks,
                                    "candidate_sha256": digest(recovery.source_hashes(files))})
            if not checks or any(check["status"] in {"environment_error", "inconclusive", "cancelled"} for check in checks):
                raise ValueError("Verification infrastructure did not produce a conclusive result.")
            review = None
            if all(check["status"] == "passed" for check in checks):
                if version == reviewer.V2:
                    checkpoint_files = files.copy()
                    saved = {"summary": changes["summary"], "edits": changes["edits"], "diff": patch,
                             "verification": checks, "review": None, "attempts": attempt, "workflow": version,
                             "source_sha256": recovery.source_hashes(files),
                             "usage": list(router.usage),
                             "duration_seconds": round(time.monotonic() - started, 3)}
                    if routing:
                        saved["routing"] = routing
                    if persistent and identity and identity == recovery.evaluator():
                        saved["recovery"] = recovery.provenance(task, identity, router)
                    checkpoint = {**saved, "digest": digest(saved)}
                    record("verified_checkpoint", checkpoint)
                if version == reviewer.V1:
                    review = router.generate("review", "Independently review correctness, security, and spec coverage.",
                                             {"specification": spec, "diff": patch}, schemas.Review)
                elif version == reviewer.V2:
                    review_pending = bool(checkpoint.get("recovery"))
                    review = grounded(files, patch, checks)
                    review_pending = False
                if review is not None:
                    record("review", review)
                artifact = {"summary": changes["summary"], "edits": changes["edits"], "diff": patch,
                            "verification": checks, "review": review, "usage": list(router.usage),
                            "attempts": attempt, "duration_seconds": round(time.monotonic() - started, 3)}
                if routing:
                    artifact["routing"] = {**routing, "effective_workflow": "full" if escalation else routing["workflow"]}
                high = [finding for finding in (review or {}).get("findings", [])
                        if finding["severity"] in reviewer.BLOCKING]
                if version == reviewer.SINGLE or version == reviewer.V1 and not high:
                    accept(artifact)
                    return
                if version == reviewer.V2:
                    saved = {**artifact, "source_sha256": checkpoint["source_sha256"], "workflow": version,
                             "parent_digest": checkpoint["digest"]}
                    checkpoint = {**saved, "digest": digest(saved)}
                    record("checkpoint_review", checkpoint)
                    unresolved = [finding for finding in high if finding["validation"] == "UNVERIFIED"]
                    confirmed = [finding for finding in high if finding["validation"] == "CONFIRMED"]
                    if unresolved:
                        escalate("High-risk reviewer claims require independent verification or human review.", checkpoint)
                        return
                    if not confirmed:
                        accept(artifact)
                        return
                    claims = {finding["fingerprint"] for finding in confirmed}
                    if claims & seen_claims or attempt > task["max_retries"]:
                        escalate("Confirmed blocking reviewer findings remain unresolved.", checkpoint)
                        return
                    promote("confirmed_security_or_correctness_finding", attempt)
                    seen_claims.update(claims)
                    record("correction_trigger", {"attempt": attempt, "reason": "confirmed_review_findings",
                                                  "finding_ids": [finding["id"] for finding in confirmed]})
                    correction = {"findings": confirmed, "instruction": "Fix only these confirmed findings. Preserve the verified API contract."}
                    source = checkpoint_files
                    continue
            details = {"attempt": attempt, "checks": checks, "review": review}
            if version == reviewer.V2 and checkpoint is not None:
                record("correction_regression", {"attempt": attempt, "restored_digest": checkpoint["digest"],
                                                 "restored_for_retry": attempt <= task["max_retries"]})
                source = checkpoint_files
                if attempt > task["max_retries"]:
                    escalate("The correction regressed. A verified candidate remains available with unresolved review findings.", checkpoint)
                    return
            if attempt > task["max_retries"]:
                finish("failed", {"error": "Verification or review failed after the allowed attempts.",
                                  "failed_stage": queued}, details)
                return
            promote("verification_failure", attempt)
            if version != reviewer.V1:
                record("correction_trigger", {"attempt": attempt, "reason": "deterministic_checks"})
                correction = {"instruction": "Correct the failed checks within the approved scope. Preserve existing API inputs, defaults and outputs.",
                              "verification": reviewer.check_summaries(checks)}
                if version == reviewer.V2 and checkpoint:
                    correction["findings"] = [finding for finding in checkpoint["review"]["findings"]
                                              if finding["validation"] == "CONFIRMED" and finding["severity"] in reviewer.BLOCKING]
                if source is original:
                    source = files
                continue
            feedback = details
            if verify_candidate:
                feedback = {**details, "checks": [
                    {"status": check["status"]} for check in checks
                ]}
            correction = router.generate("failure_analysis", "Suggest a focused correction and regression test.",
                                         {**feedback, "diff": patch}, schemas.Correction)
            record("correction", correction)
    except Conflict:
        return
    except Exception as exc:  # noqa: BLE001 - persist failed job state at the worker boundary
        stage = "publish_failed" if queued == "publish_queued" else "failed"
        safe = (str(exc) if type(exc) is ValueError or isinstance(exc, ModelUnavailable) else
                "Remote service request failed." if isinstance(exc, httpx.HTTPError) else "Worker operation failed.")
        LOGGER.warning("Task %s failed at %s (%s)", task_id, active, type(exc).__name__)
        try:
            changes = {"error": safe, "failed_stage": queued}
            if checkpoint is not None:
                changes["verified_checkpoint"] = checkpoint
            if review_pending and isinstance(exc, ModelUnavailable):
                stage = "verified_awaiting_review"
                changes["review_accounting"] = {
                    "tokens": getattr(router, "tokens", 0), "cost": getattr(router, "cost", 0), "usage": list(router.usage),
                }
            elif queued == "review_queued":
                stage = "review_required"
            finish(stage, changes, {"reason": safe})
        except Conflict:
            return

