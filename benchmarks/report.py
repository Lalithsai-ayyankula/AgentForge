import argparse
import csv
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from .run import ROOT


def aggregate(runs):
    successes = sum(run["status"] == "SUCCESS" for run in runs)
    priced = [run["estimated_cost_usd"] for run in runs if run["estimated_cost_usd"] is not None]
    solved = {run["task"] for run in runs if run["status"] == "SUCCESS" and "task" in run}
    reached_coding = [run for run in runs if run.get("reached_coding", bool(run.get("changed_files")))]
    first = sum(run["status"] == "SUCCESS" and not run["correction_retries"] for run in runs)
    latencies = sorted(run["duration_seconds"] for run in runs)
    evaluable = [row for row in runs if row.get("functional_success") is not None]
    review_rows = [row for row in runs if row.get("review_metrics") is not None]
    reviewed = [row for row in review_rows if row["pipeline"] != "single-agent"]
    review_totals = {}
    for key in ("total", "confirmed", "contradicted", "unverified", "correction_triggering",
                "correction_regressions", "checkpoint_restorations"):
        values = [row["review_metrics"][key] for row in review_rows if row["review_metrics"].get(key) is not None]
        review_totals[key] = sum(values) if values else None
    return {
        "runs": len(runs), "successful": successes, "unsuccessful": len(runs) - successes,
        "distinct_tasks_solved": len(solved),
        "distinct_tasks_attempted": len({run["task"] for run in runs if "task" in run}),
        "distinct_tasks_reaching_coding": len({run["task"] for run in reached_coding if "task" in run}),
        "first_attempt_success_rate": first / len(runs) if runs else None,
        "success_after_correction": successes - first,
        "coding_success_rate": sum(run["status"] == "SUCCESS" for run in reached_coding) / len(reached_coding)
        if reached_coding else None,
        "functional_success_rate": sum(row["functional_success"] for row in evaluable) / len(evaluable)
        if evaluable else None,
        "functional_evidence_runs": len(evaluable),
        "workflow_distribution": dict(Counter(
            (row.get("workflow_routing") or {}).get("workflow", row["pipeline"]) for row in runs
        )),
        "workflow_escalation_rate": sum(bool(row.get("workflow_escalations")) for row in runs) / len(runs)
        if runs else None,
        "known_estimated_usd": sum(row["known_call_estimated_cost_usd"] for row in runs
                                   if row.get("known_call_estimated_cost_usd") is not None)
        if any(row.get("known_call_estimated_cost_usd") is not None for row in runs) else None,
        "average_requests": statistics.mean(run["requests"] for run in runs if "requests" in run)
        if any("requests" in run for run in runs) else None,
        "review_rejection_rate": sum(bool(row["review_metrics"].get("blocked")) for row in reviewed) / len(reviewed)
        if reviewed else None,
        "review_findings": review_totals if review_rows else None,
        "review_regression_rate": sum(bool(row["review_metrics"].get("correction_regressions"))
                                      for row in reviewed) / len(reviewed) if reviewed else None,
        "security_policy_violations": sum(row.get("security_policy_violations", 0) for row in runs),
        "task_success_rate": successes / len(runs) if runs else None,
        "average_seconds": statistics.mean(run["duration_seconds"] for run in runs) if runs else None,
        "latency_distribution": {
            "min_seconds": latencies[0], "median_seconds": statistics.median(latencies),
            "p90_seconds": statistics.quantiles(latencies, n=10, method="inclusive")[8] if len(latencies) > 1
            else latencies[0], "max_seconds": latencies[-1],
        } if latencies else None,
        "priced_runs": len(priced),
        "pricing_status_counts": dict(Counter(row.get("pricing_status") or (
            "full" if row["estimated_cost_usd"] is not None else
            "partial" if row.get("known_call_estimated_cost_usd") is not None else "unpriced"
        ) for row in runs)),
        "pricing_coverage": len(priced) / len(runs) if runs else None,
        "average_estimated_usd": statistics.mean(priced) if priced else None,
        "estimated_cost_per_success": sum(priced) / successes if successes and len(priced) == len(runs) else None,
        "estimated_cost_per_distinct_solved_task": sum(priced) / len(solved)
        if solved and len(priced) == len(runs) else None,
        "average_correction_retries": statistics.mean(run["correction_retries"] for run in runs) if runs else None,
        "average_provider_retries": statistics.mean(run["provider_retries"] for run in runs) if runs else None,
        "retry_rate": sum(run["correction_retries"] + run["provider_retries"] > 0 for run in runs) / len(runs)
        if runs else None,
        "provider_retry_rate": sum(run["provider_retries"] > 0 for run in runs) / len(runs) if runs else None,
        "coding_correction_rate": sum(run["correction_retries"] > 0 for run in reached_coding) / len(reached_coding)
        if reached_coding else None,
        "human_intervention_rate": sum(run["unplanned_human_interventions"] > 0 for run in runs) / len(runs)
        if runs else None,
        "failure_distribution": dict(Counter(
            run.get("failure_kind") or run.get("failure_stage") or run["status"]
            for run in runs if run["status"] != "SUCCESS"
        )),
        "provider_blocked_runs": sum(run["status"] != "SUCCESS" and (
            run.get("failure_kind") in {"rate_limit", "quota_exhausted", "daily_quota", "authentication",
                                        "unsupported_model", "provider_outage", "network_timeout", "provider_cooldown"}
            or (run.get("failure_stage") is None and "HTTP 429" in (run.get("failure_reason") or ""))
        ) for run in runs),
        "configurations": sorted({f"{r['provider']}/{r['model']} | {r['pipeline']} | {r['prompt_version']}" for r in runs}),
    }


def read_runs(directory):
    runs = []
    for path in sorted(directory.glob("*/summary.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if row["task"] == "pagination":
            row = {"origin": "historical", "difficulty": "easy", "category": "pagination", **row}
            if row["status"] == "FAILED" and not row.get("changed_files") and "routing budget" in (
                row.get("failure_reason") or ""
            ):
                trace = path.parent / "execution_trace.json"
                if trace.is_file() and any(e.get("data", {}).get("http_status") == 429
                                           for e in json.loads(trace.read_text(encoding="utf-8"))):
                    row["failure_kind"] = "rate_limit"
        # Older summaries could carry a transient retry into a later terminal
        # verification or review failure. Keep the saved artifacts unchanged.
        if row.get("failure_stage") in {"verification", "review"} and (row.get("failure_reason") or "").startswith(
            "Verification or review failed"
        ):
            row = {**row, "failure_kind": None}
        if (row["status"] == "FAILED" and not row.get("failure_kind") and not row.get("requests")
                and row.get("retry_deferred_seconds", 0) > 0):
            row = {**row, "failure_kind": "provider_cooldown",
                   "failure_reason": "Dispatch was deferred by the shared provider gate. No model request was sent."}
        runs.append(row)
    return sorted(runs, key=lambda row: row.get("started_at", ""), reverse=True)


def report(runs):
    groups = {}
    for field in ("task", "difficulty", "category", "origin", "prompt_version", "pipeline"):
        groups[field] = {value: aggregate([row for row in runs if row.get(field) == value])
                         for value in sorted({row[field] for row in runs if row.get(field)})}
    evaluator_versions = {row.get("evaluator_version") or "historical" for row in runs}
    groups["evaluator_version"] = {
        version: aggregate([row for row in runs if (row.get("evaluator_version") or "historical") == version])
        for version in sorted(evaluator_versions)
    }
    return {"aggregate": aggregate(runs), "groups": groups, "runs": runs}


def matched_strategies(manifests, runs):
    from backend.app.adaptive import ADAPTIVE
    from backend.app.reviewer import SINGLE, V1, V2

    saved = {row["run_id"]: row for row in runs}
    matched = []
    planned = 0
    for manifest in manifests:
        cells = {}
        for job in manifest["jobs"]:
            if job.get("recovery_of"):
                continue
            cells.setdefault((job["task"], job["trial"]), {})[job.get("workflow")] = job
        for (task, trial), jobs in cells.items():
            if set(jobs) != {SINGLE, V2, ADAPTIVE if manifest.get("approved_spec_only") else V1}:
                continue
            planned += 1
            rows = [saved.get(job.get("run_id")) for job in jobs.values()]
            if all(rows) and len({(row["base"], row["provider"], row["model"],
                                   row.get("experiment_source_sha256"), row.get("evaluator_version"))
                                  for row in rows}) == 1:
                matched.append({"suite_id": manifest["suite_id"], "task": task, "trial": trial,
                                "all_strategies_called_model": all(row.get("requests", 0) > 0 for row in rows),
                                "runs": {row["prompt_version"]: row["run_id"] for row in rows}})
    ids = {run for cell in matched for run in cell["runs"].values()}
    return {"planned_cells": planned, "matched_cells": matched,
            "model_exercised_cells": sum(cell["all_strategies_called_model"] for cell in matched),
            "groups": report([row for row in runs if row["run_id"] in ids])["groups"]["pipeline"]}


def main():
    parser = argparse.ArgumentParser(description="Report saved benchmark results.")
    parser.add_argument("--results", type=type(ROOT), default=ROOT / "results")
    parser.add_argument("--format", choices=["text", "json", "csv"], default="text")
    parser.add_argument("--provider", help="Filter to one provider.")
    parser.add_argument("--model", help="Filter to one exact model ID.")
    parser.add_argument("--task")
    parser.add_argument("--difficulty")
    parser.add_argument("--category")
    parser.add_argument("--status")
    parser.add_argument("--workflow")
    parser.add_argument("--suite-manifest", type=Path, action="append", help="Limit reporting to these suite manifests.")
    args = parser.parse_args()
    manifests = [json.loads(path.read_text(encoding="utf-8")) for path in args.suite_manifest or []]
    jobs = [job for manifest in manifests for job in manifest["jobs"]]
    run_ids = {job.get("run_id") for job in jobs} if manifests else None
    runs = [run for run in read_runs(args.results) if (run_ids is None or run["run_id"] in run_ids) and all(
        not getattr(args, field) or run.get(field) == getattr(args, field)
        for field in ("task", "provider", "model", "difficulty", "category", "status")
    ) and (not args.workflow or run["prompt_version"] == args.workflow)]
    summary = aggregate(runs)
    suite = ({
        "planned": len(jobs),
        "status": "COMPLETE" if all(manifest["status"] == "COMPLETE" for manifest in manifests) else "PARTIAL",
        "stop_reasons": [manifest["stop_reason"] for manifest in manifests if manifest.get("stop_reason")],
        "jobs": jobs, "job_statuses": dict(Counter(job["status"] for job in jobs)),
        "budgets": [{"suite_id": manifest["suite_id"], "accounting": manifest.get("budget"),
                     "preflight": manifest.get("preflight")} for manifest in manifests],
    } if manifests else None)
    if args.format == "json":
        comparison = matched_strategies(manifests, runs)
        print(json.dumps({**report(runs), **({"suite": suite} if suite else {}),
                          **({"comparison": comparison} if comparison["planned_cells"] else {})}, indent=2))
    elif args.format == "csv":
        fields = ["run_id", "task", "origin", "category", "difficulty", "status", "base",
                  "provider", "model", "pipeline", "prompt_version",
                  "duration_seconds", "requests", "input_tokens", "output_tokens", "estimated_cost_usd",
                  "correction_retries", "provider_retries", "unplanned_human_interventions", "failure_kind",
                  "failure_stage", "failure_reason", "functional_success", "terminal_verification_passed",
                  "pricing_status", "known_input_tokens", "known_output_tokens", "known_call_estimated_cost_usd",
                  "unknown_reserved_usd", "actual_billing_usd", "legacy_held_usd"]
        writer = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        recorded = {job["run_id"]: job for job in jobs if job.get("run_id")}
        writer.writerows({**row, **recorded.get(row["run_id"], {}).get("costs", {}),
                          "legacy_held_usd": recorded.get(row["run_id"], {}).get("charged_usd")} for row in runs)
    else:
        for key, value in summary.items():
            print(f"{key}: {value if value is not None else 'unavailable'}")
        for run in runs:
            print(f"{run['run_id']}  {run['status']}  {run['duration_seconds']:.2f}s")
        for field, groups in report(runs)["groups"].items():
            print(field + ":")
            for name, metrics in groups.items():
                print(f"  {name}: {metrics['successful']}/{metrics['runs']} successful")
        if suite:
            print(f"Suite {suite['status']}: {suite['job_statuses']}")
            for campaign in suite["budgets"]:
                if campaign["accounting"] is not None:
                    print(f"Campaign budget {campaign['suite_id']}: {campaign['accounting']}")
        if len(runs) < 2:
            print("A single trial does not establish statistical significance.")


if __name__ == "__main__":
    main()

