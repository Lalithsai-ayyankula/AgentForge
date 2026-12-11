import json
import uuid

from .repository import digest

RULES = {
    "provider_rate_limit": ("Inspect quota and Retry-After.", "Test a deferred 429.", "Preserve shared cooldowns."),
    "provider_unavailability": ("Inspect the last provider outcome.", "Simulate an unavailable provider.", "Preserve review checkpoints."),
    "environment_failure": ("Run infrastructure preflight.", "Test missing infrastructure.", "Require a passing preflight."),
    "specification_error": ("Review the approved requirements.", "Test ambiguous requirements.", "Require explicit scope."),
    "planning_error": ("Inspect the approved and proposed file sets.", "Test a plan outside scope.", "Reject plans outside policy."),
    "coding_error": ("Inspect coding evidence.", "Reproduce the failure with a minimal fixture.", "Require a nonempty scoped patch."),
    "verification_failure": ("Inspect protected check results.", "Add a regression reproducing the failed behavior.", "Keep protected checks mandatory."),
    "reviewer_false_positive": ("Compare the claim with pinned source.", "Add a contradicted-claim fixture.", "Require reproducible evidence for blocking findings."),
    "review_induced_regression": ("Compare the checkpoint and correction.", "Reproduce the regression from the correction.", "Restore verified candidates after regressions."),
    "security_policy_violation": ("Inspect the rejected operation.", "Add a negative enforcement test.", "Reject out-of-policy operations."),
    "budget_exhaustion": ("Reconcile measured usage and reservations.", "Test the exhausted budget boundary.", "Share the run budget across attempts."),
    "human_approval_rejection": ("Review the operator decision.", "Test that a rejected run cannot progress.", "Preserve approval gates."),
}


def capture(db, task, status, at):
    events = [(row["seq"], row["status"], json.loads(row["data"])) for row in db.execute(
        "SELECT seq,status,data FROM events WHERE task=? ORDER BY seq DESC LIMIT 60", (task["id"],)
    )]
    last = events[0][0]
    events = [event for event in events if event[0] > next(
        (seq for seq, stage, _ in events if stage in {"execution_queued", "spec_queued", "publish_queued"}), 0,
    )]
    stages = {stage for _, stage, _ in events}
    call = next((data for _, stage, data in events if stage == "model_call"), {})
    checks = next((data["checks"] for _, stage, data in events if stage == "verification"), [])
    review = next((data for _, stage, data in events if stage == "review"), {})
    error = task.get("error") or ""
    failed_stage = call.get("stage") or task.get("failed_stage") or status
    if status == "rejected":
        category = "human_approval_rejection"
    elif stages & {"scope_violation", "security_violation"} or "credential material" in error or "outside the approved" in error:
        category = "security_policy_violation"
    elif "correction_regression" in stages:
        category = "review_induced_regression"
    elif "model_budget" in stages or call.get("status") == "budget_exceeded":
        category = "budget_exhaustion"
    elif call.get("failure_kind") in {"rate_limit", "daily_quota", "quota_exhausted"}:
        category = "provider_rate_limit"
    elif call.get("status") == "provider_error":
        category = "provider_unavailability"
    elif ("infrastructure" in error or "interrupted" in error or status == "publish_failed"
          or any(check["status"] == "environment_error" for check in checks)):
        category = "environment_failure"
    elif any(check["status"] != "passed" for check in checks) or status == "review_required":
        category = "verification_failure"
        failed_stage = "verification" if checks and any(check["status"] != "passed" for check in checks) else "review"
    elif any(finding.get("validation") == "CONTRADICTED" for finding in review.get("findings", [])):
        category = "reviewer_false_positive"
        failed_stage = "review"
    else:
        category = {"analysis": "specification_error", "specification": "specification_error",
                    "spec_queued": "specification_error", "planning": "planning_error"}.get(failed_stage, "coding_error")
    action, test, rule = RULES[category]
    evidence = {"run_id": task.get("run_id"), "task_id": task["id"], "workflow": task.get("workflow_version"),
                "stage": failed_stage, "classification": category, "terminal_event": last,
                "supporting_events": [seq for seq, _, _ in events[:12]],
                "root_cause": "Pinned source contradicted a reviewer finding."
                if category == "reviewer_false_positive" else None}
    proposal = {"evidence": evidence, "change": action, "regression_test": test, "suggested_rule": rule,
                "expected_benefit": "Detect or contain a recurrence of the observed failure.",
                "regression_risk": "A changed policy could misclassify valid runs or reduce coverage.",
                "required_validation": "Reproduce the failure and run the affected regression suite."}
    db.execute("INSERT INTO learning_proposals VALUES (?,?,?,?,?,?,?,?)",
               (uuid.uuid4().hex, at, "pending", digest(proposal), json.dumps(proposal), None, None, None))
