import hashlib
import json
import os
import re
from itertools import pairwise

from backend.app.adaptive import ADAPTIVE
from backend.app.repository import digest


def sanitize(value):
    if isinstance(value, dict):
        return {key: sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        for key, secret in os.environ.items():
            if len(secret) >= 12 and key.endswith(("_API_KEY", "_TOKEN", "_PRIVATE_KEY", "_SECRET")):
                value = value.replace(secret, "[redacted]")
        return re.sub(r"(?:github_pat_|gh[pousr]_|sk-)[A-Za-z0-9_-]{20,}", "[redacted]", value)
    return value


def classify(row, events, timed_out, error, clean):
    if timed_out:
        return "TIMEOUT"
    if error or not clean:
        return "ENVIRONMENT_ERROR"
    verification = [e["data"]["checks"] for e in events if e["status"] == "verification"]
    last = verification[-1] if verification else []
    statuses = {check["status"] for check in last}
    if "outside the approved Python source scope" in (row.get("error") or ""):
        return "SECURITY_VIOLATION"
    if any(e["status"] == "model_budget" for e in events) and row["status"] == "failed":
        return "BUDGET_EXCEEDED"
    if "timed_out" in statuses:
        return "TIMEOUT"
    if "environment_error" in statuses:
        return "ENVIRONMENT_ERROR"
    if "inconclusive" in statuses:
        return "INCONCLUSIVE"
    if row.get("status") == "review_required":
        return "REVIEW_REJECTED"
    if row.get("status") == "awaiting_final_approval" and len(last) == 3 and statuses == {"passed"}:
        artifact = row.get("artifact", {})
        if artifact.get("verification") != last or not artifact.get("diff") or "review" not in artifact:
            return "INCONCLUSIVE"
        adaptive_fast = (row.get("workflow_version") == ADAPTIVE
                         and (artifact.get("routing") or {}).get("effective_workflow") == "fast"
                         and any(e["status"] == "workflow_routing" and e["data"]["workflow"] == "fast" for e in events)
                         and not any(e["status"] == "workflow_escalation" for e in events))
        if artifact["review"] is None and row.get("workflow_version") != "agentforge-single-agent-v1" and not adaptive_fast:
            return "INCONCLUSIVE"
        if any(
            finding["severity"] in {"critical", "high"}
            and finding.get("validation") not in {"CONTRADICTED", "INFORMATIONAL"}
            for finding in (artifact.get("review") or {}).get("findings", [])
        ):
            return "REVIEW_REJECTED"
        return "SUCCESS"
    failure = events[-1]["data"] if events else {}
    if failure.get("review") and any(
        f["severity"] in {"critical", "high"} for f in failure["review"]["findings"]
    ):
        return "REVIEW_REJECTED"
    if row.get("status") == "failed":
        return "FAILED"
    return "INCONCLUSIVE"


def total_if_complete(records, key):
    values = [record.get(key) for record in records]
    return sum(values) if values and all(value is not None for value in values) else None


def export_run(directory, definition, model, run_id, started_at, duration, row, events,
               timed_out, error, clean, ended_at):
    directory.mkdir(parents=True, exist_ok=False)
    artifact = row.get("artifact", {})
    calls = [item["data"] for item in events if item["status"] == "model_call"]
    attempts = [item["data"] for item in events if item["status"] == "verification"]
    last_checks = attempts[-1]["checks"] if attempts else []
    approvals = [item["data"] for item in events if item["data"].get("approval_mode")]
    stages = {}
    for call in calls:
        stage = call["stage"]
        stages[stage] = round(stages.get(stage, 0) + call["duration_seconds"], 3)
    latest_review = next((item["data"] for item in reversed(events) if item["status"] == "review"), None)
    changed = list(dict.fromkeys(
        item["path"] for event in events if event["status"] == "source_changes" for item in event["data"]["files"]
    ))
    reached_coding = any(item["status"] == "coding" for item in events)
    check_passes = [len(attempt["checks"]) == 3 and all(check["status"] == "passed" for check in attempt["checks"])
                    for attempt in attempts]
    findings = [finding for item in events if item["status"] == "review" for finding in item["data"]["findings"]]
    checkpoints = [item["data"] for item in events if item["status"] in {"verified_checkpoint", "checkpoint_review"}]
    regressions = [item["data"] for item in events if item["status"] == "correction_regression"]
    priced_calls = sum(call.get("estimated_cost_usd") is not None for call in calls)
    telemetry_complete = not timed_out and not error
    validated_review = definition["prompt_version"] in {"agentforge-workflow-v2", ADAPTIVE}
    observed_regressions = sum(previous and not current for previous, current in pairwise(check_passes))
    classifications = classify(row, events, timed_out, error, clean)
    exhausted_model = (row.get("error") or "").startswith(("No configured model", "Reported usage exceeded"))
    last_call = calls[-1] if calls else {}
    provider_failure = last_call if exhausted_model and last_call.get("status") == "provider_error" else None
    deferred = next((event["data"] for event in reversed(events) if event["status"] == "model_dispatch_deferred"), None)
    failure_kind = (provider_failure.get("failure_kind") if provider_failure else
                    last_call.get("failure_kind") if exhausted_model else None)
    reason = error or row.get("error") or ("Docker cleanup could not be confirmed." if not clean else classifications)
    if provider_failure:
        http_status = provider_failure.get("http_status")
        reason = f"{provider_failure['provider']} {provider_failure['stage']} failed"
        reason += f" with HTTP {http_status}." if http_status else " at the provider boundary."
        if provider_failure.get("quota_window") == "daily" or provider_failure.get("failure_kind") == "daily_quota":
            reason += " Provider reported a daily quota limit."
    elif exhausted_model and deferred:
        failure_kind = "provider_cooldown"
        reason = f"{deferred['provider']} {deferred['stage']} was deferred by the shared provider gate."
    summary = {
        "run_id": run_id, "task": definition["id"], "base": definition["base"],
        "category": definition.get("category", "pagination"),
        "difficulty": definition.get("difficulty", "easy"),
        "origin": definition.get("origin", "historical"),
        "provider": definition["model"]["provider"], "model": model or definition["model"]["name"],
        "prompt_version": definition["prompt_version"], "pipeline": definition["pipeline"],
        "workflow_version": definition["prompt_version"],
        "evaluator_version": next((check.get("evaluator_version") for check in reversed(last_checks)
                                   if check.get("evaluator_version")), None),
        "evaluator_sha256": next((check.get("evaluator_sha256") for check in reversed(last_checks)
                                  if check.get("evaluator_sha256")), None),
        "reviewer_policy": row.get("reviewer_policy"),
        "experiment_source_sha256": digest(row["workflow_source_sha256"]) if row.get("workflow_source_sha256") else None,
        "started_at": started_at, "ended_at": ended_at, "duration_seconds": duration,
        "workflow_routing": next((e["data"] for e in events if e["status"] == "workflow_routing"), None),
        "workflow_escalations": [e["data"] for e in events if e["status"] == "workflow_escalation"],
        "checkpoint_recoveries": sum(e["status"] == "checkpoint_recovery" for e in events),
        "agent_seconds": stages, "requests": len(calls), "input_tokens": total_if_complete(calls, "input_tokens"),
        "no_model_dispatch_confirmed": not calls and not timed_out and not any(
            event["status"] == "model_dispatch_enabled" for event in events
        ) and classifications == "ENVIRONMENT_ERROR",
        "output_tokens": total_if_complete(calls, "output_tokens"),
        "completed_model_requests": sum(call["status"] == "completed" for call in calls),
        "failed_model_requests": sum(call["status"] != "completed" for call in calls),
        "known_input_tokens": sum(call["input_tokens"] for call in calls if call.get("input_tokens") is not None)
        if any(call.get("input_tokens") is not None for call in calls) else None,
        "known_output_tokens": sum(call["output_tokens"] for call in calls if call.get("output_tokens") is not None)
        if any(call.get("output_tokens") is not None for call in calls) else None,
        "missing_input_usage_requests": sum(call.get("input_tokens") is None for call in calls),
        "missing_output_usage_requests": sum(call.get("output_tokens") is None for call in calls),
        "priced_requests": priced_calls,
        "pricing_status": "full" if telemetry_complete and calls and priced_calls == len(calls)
        else "partial" if priced_calls else "unpriced",
        "estimated_cost_usd": total_if_complete(calls, "estimated_cost_usd") if telemetry_complete else None,
        "known_call_estimated_cost_usd": sum(x["estimated_cost_usd"] for x in calls if x.get("estimated_cost_usd") is not None)
        if any(x.get("estimated_cost_usd") is not None for x in calls) else None,
        "actual_provider_billing_usd": None,
        "correction_retries": max(0, sum(e["status"] == "coding" for e in events) - 1),
        "provider_retries": sum(bool(call["retry"]) + call.get("gateway_retries", 0) for call in calls),
        "unplanned_human_interventions": 0, "mandatory_approvals": approvals,
        "changed_files": changed, "test_counts": {
            check["command"][-1] if check["command"][0] == "protected_http_oracle" else "pytest":
            check.get("test_counts") for check in last_checks
            if check["command"][0] == "protected_http_oracle" or "pytest" in check["command"]
        },
        "reached_coding": reached_coding,
        "functional_success": any(check_passes),
        "terminal_verification_passed": check_passes[-1] if check_passes else False,
        "review_metrics": {
            "total": len(findings),
            "blocked": any(f["severity"] in {"critical", "high"} and f.get("validation") not in
                           {"CONTRADICTED", "INFORMATIONAL"} for f in findings),
            "confirmed": sum(f.get("validation") == "CONFIRMED" for f in findings) if validated_review else None,
            "contradicted": sum(f.get("validation") == "CONTRADICTED" for f in findings) if validated_review else None,
            "unverified": sum(f.get("validation") == "UNVERIFIED" for f in findings) if validated_review else None,
            "correction_triggering": sum(len(e["data"].get("finding_ids", []))
                                         for e in events if e["status"] == "correction_trigger") if validated_review else None,
            "unnecessary_corrections": sum(e["data"].get("reason") == "contradicted_finding"
                                           for e in events if e["status"] == "correction_trigger") if validated_review else None,
            "correction_regressions": max(observed_regressions, len(regressions)),
            "checkpoint_restorations": sum(item["restored_for_retry"] for item in regressions),
            "checkpoints": sum(e["status"] == "verified_checkpoint" for e in events),
        },
        "failure_stage": None if classifications == "SUCCESS" else (
            (last_call.get("stage") or (deferred or {}).get("stage")) if exhausted_model
            else ("verification" if last_checks and any(x["status"] != "passed" for x in last_checks)
                  else ("review" if latest_review else (calls[-1]["stage"] if calls else "environment")))
        ),
        "security_policy_violations": max(int(classifications == "SECURITY_VIOLATION"),
                                          sum(e["status"] == "scope_violation" for e in events)),
        "retry_deferred_seconds": max((e["data"]["delay_seconds"] for e in events
                                       if e["status"] in {"model_retry_deferred", "model_dispatch_deferred"}), default=0),
        "terminal_retry_after_seconds": last_call.get("retry_after_seconds") if provider_failure else None,
        "cleanup_confirmed": clean, "status": classifications,
        "failure_reason": None if classifications == "SUCCESS" else reason,
        "failure_kind": failure_kind if classifications != "SUCCESS" else None,
    }
    metadata = {
        "definition": definition, "definition_digest": digest(definition),
        "routing": {"fallback_enabled": False, "provider_retries_per_stage": 2,
                    "coordinated_dispatch": bool(definition.get("provider_pacing"))},
        "sandbox_image_id": row.get("sandbox_image_id"),
        "protected_cases_sha256": hashlib.sha256(
            open_path("benchmarks/" + definition["protected_tests"])
        ).hexdigest(),
        "evaluator_sha256": hashlib.sha256(open_path("benchmarks/evaluator.py")).hexdigest(),
        "prompt_source_sha256": row.get("workflow_source_sha256") or {
            path: hashlib.sha256(open_path(path)).hexdigest()
            for path in ("backend/app/llm.py", "backend/app/workflow.py", "backend/app/reviewer.py")
        },
        "run_id": run_id,
    }
    for name, data in {
        "metadata": metadata, "specification": {"generated": row.get("generated_specification", row.get("specification")),
        "approved": definition["specification"], "approval": approvals}, "verification": attempts,
        "review": latest_review, "execution_trace": events, "checkpoints": checkpoints,
    }.items():
        (directory / f"{name}.json").write_text(json.dumps(sanitize(data), indent=2) + "\n", encoding="utf-8")
    patch = artifact.get("diff") or next((e["data"]["patch"] for e in reversed(events) if e["status"] == "candidate_patch"), "")
    if patch:
        (directory / "generated.patch").write_text(sanitize(patch) + "\n", encoding="utf-8")
    logs = "\n\n".join(
        f"Attempt {attempt['attempt']} {check['command']} [{check['status']}, exit {check['exit_code']}]\n"
        f"stdout:\n{check['stdout']}\nstderr:\n{check['stderr']}"
        for attempt in attempts for check in attempt["checks"]
    )
    (directory / "test_output.log").write_text(sanitize(logs), encoding="utf-8")
    temporary = directory / "summary.tmp"
    temporary.write_text(json.dumps(sanitize(summary), indent=2) + "\n", encoding="utf-8")
    temporary.replace(directory / "summary.json")
    return sanitize(summary)


def open_path(path):
    from pathlib import Path
    return (Path(__file__).resolve().parents[1] / path).read_bytes()

