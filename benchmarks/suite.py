import json
import math
import subprocess
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import httpx
from filelock import FileLock, Timeout

from backend.app.repository import digest
from backend.app.reviewer import V1
from backend.app.store import now


def write_state(path, manifest):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def profile_key(task):
    return task["id"] if task["prompt_version"] == V1 else task["id"] + "@" + task["prompt_version"]


def new_manifest(tasks, repeat, max_cost, max_seconds):
    return {
        "suite_id": uuid.uuid4().hex,
        "created_at": now(),
        "limits": {"estimated_usd": max_cost, "seconds": max_seconds},
        "elapsed_seconds": 0.0,
        "configuration": {profile_key(task): digest(task) for task in tasks},
        "order": list(dict.fromkeys(profile_key(task) for task in tasks)),
        "provider_pacing": any(task.get("provider_pacing") for task in tasks),
        **({"approved_spec_only": True} if any(t.get("approved_spec_only") for t in tasks) else {}),
        "jobs": [{"task": task["id"], "profile": profile_key(task), "workflow": task["prompt_version"],
                  "trial": trial, "status": "PENDING", "run_id": None}
                 for trial in range(1, repeat + 1) for task in tasks],
    }


def completed(job, result, reserve):
    known = result.get("known_call_estimated_cost_usd")
    complete = result.get("estimated_cost_usd")
    estimates = [value for value in (known, complete) if value is not None]
    if any(not math.isfinite(value) or value < 0 for value in estimates):
        raise ValueError("Invalid provider cost telemetry.")
    known = max(estimates, default=None)
    no_dispatch = (result["status"] == "ENVIRONMENT_ERROR" and result.get("no_model_dispatch_confirmed") is True
                   and result.get("requests") == 0 and known is None)
    unknown = 0.0 if no_dispatch or complete is not None else max(0, reserve - (known or 0))
    job.update(status=result["status"], run_id=result["run_id"],
               failure_kind=result.get("failure_kind"), failure_reason=result.get("failure_reason"),
               cooldown=max(result.get("retry_deferred_seconds") or 0, result.get("terminal_retry_after_seconds") or 0),
               costs={"known_estimated_usd": known, "unknown_reserved_usd": unknown,
                      "actual_billing_usd": result.get("actual_provider_billing_usd"),
                      "no_model_dispatch_confirmed": no_dispatch})


def budget(manifest):
    settled = [job["costs"] for job in manifest["jobs"] if "costs" in job]
    known = sum(item["known_estimated_usd"] or 0 for item in settled)
    unknown = sum(item["unknown_reserved_usd"] for item in settled)
    active = sum(j.get("active_reservation_usd", 0) for j in manifest["jobs"] if j["status"] == "RUNNING")
    legacy = sum(j.get("charged_usd", 0) for j in manifest["jobs"] if "costs" not in j)
    interrupted = sum(attempt["reserved_usd"] for j in manifest["jobs"]
                      for attempt in j.get("interrupted_reservations", []))
    limit = manifest["limits"]["estimated_usd"]
    billing = [item["actual_billing_usd"] for item in settled if not item["no_model_dispatch_confirmed"]]
    return {"limit_usd": limit, "known_estimated_usd": known, "unknown_reserved_usd": unknown + interrupted,
            "legacy_held_usd": legacy, "active_reserved_usd": active,
            "actual_billing_usd": sum(billing) if billing and None not in billing and not legacy and not interrupted
            and not active else None,
            "available_usd": limit - known - unknown - legacy - interrupted - active}


def schedule(tasks, destination, suite_path, *, repeat, concurrency, max_cost, max_seconds, cooldown,
             resume=False, pilot=None, recovery_runs=(), recover_interrupted=False):
    from .preflight import check_campaign
    from .run import cleanup, run_once, trial_lease

    lookup = {profile_key(task): task for task in tasks}
    suite_path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(suite_path) + ".lock", timeout=0):
        if resume:
            manifest = json.loads(suite_path.read_text(encoding="utf-8"))
            if manifest["configuration"] != {key: digest(task) for key, task in lookup.items()}:
                raise ValueError("Suite configuration changed. Resume with the original task and model settings.")
        else:
            if suite_path.exists():
                raise ValueError("Suite already exists. Use --resume or choose another manifest.")
            manifest = new_manifest(tasks, repeat, max_cost, max_seconds)
        if pilot and not any(j["task"] == pilot for j in manifest["jobs"]):
            raise ValueError("Pilot task is outside the campaign.")
        if not resume and (recovery_runs or recover_interrupted):
            raise ValueError("Recovery requires --resume.")
        if resume and manifest.get("pilot_task"):
            if pilot and pilot != manifest["pilot_task"]:
                raise ValueError("A saved campaign's pilot task cannot be changed.")
            if not pilot and not manifest.get("full_campaign_authorized"):
                if max_cost is None or max_seconds is None:
                    raise ValueError("Resuming beyond the pilot requires explicit --max-suite-cost and --max-suite-seconds.")
                manifest["full_campaign_authorized"] = True
        if pilot:
            manifest["pilot_task"] = pilot
        if recovery_runs:
            for run_id in dict.fromkeys(recovery_runs):
                original = next((job for job in manifest["jobs"] if job["run_id"] == run_id), None)
                if not original or original["status"] in {"SUCCESS", "RUNNING", "PENDING", "NOT_EXECUTED"}:
                    raise ValueError(f"No terminal failed outcome to recover: {run_id}.")
                if not any(job.get("recovery_of") == run_id for job in manifest["jobs"]):
                    manifest["jobs"].append({key: original[key] for key in
                                             ("task", "profile", "workflow", "trial") if key in original}
                                            | {"status": "PENDING", "run_id": None, "recovery_of": run_id})
        if resume:
            previous_limits = manifest["limits"].copy()
            if max_cost is not None:
                manifest["limits"]["estimated_usd"] = max_cost
            if max_seconds is not None:
                manifest["limits"]["seconds"] = max_seconds
            if manifest["limits"] != previous_limits:
                manifest.setdefault("budget_changes", []).append(
                    {"at": now(), "previous": previous_limits, "limits": manifest["limits"].copy()}
                )
        manifest["status"] = "RUNNING"
        manifest["scheduled_this_invocation"] = 0
        manifest.pop("stop_reason", None)
        persisted_seconds = manifest["elapsed_seconds"]
        started = time.monotonic()

        def checkpoint():
            manifest["elapsed_seconds"] = round(persisted_seconds + time.monotonic() - started, 3)
            manifest["budget"] = budget(manifest)
            write_state(suite_path, manifest)

        for job in manifest["jobs"]:
            if job["status"] == "NOT_EXECUTED":
                job.update(status="PENDING")
                job.pop("failure_reason", None)
            if job["status"] == "RUNNING":
                artifact = destination / job["run_id"] / "summary.json"
                if artifact.exists():
                    completed(job, json.loads(artifact.read_text(encoding="utf-8")),
                              lookup[job.get("profile", job["task"])]["max_estimated_cost_usd"])
                else:
                    if not recover_interrupted:
                        manifest.update(status="PAUSED", stop_reason="interrupted_trial_requires_recovery")
                        checkpoint()
                        return manifest
                    lease = trial_lease(destination, job["run_id"])
                    try:
                        with FileLock(str(lease) + ".lock", timeout=0):
                            lease.touch()
                            if not cleanup(job["run_id"]):
                                raise ValueError("Could not confirm cleanup of an interrupted trial.")
                    except Timeout:
                        manifest.update(status="PAUSED", stop_reason="interrupted_worker_still_active")
                        checkpoint()
                        return manifest
                    job.setdefault("interrupted_run_ids", []).append(job["run_id"])
                    job.setdefault("interrupted_reservations", []).append({
                        "run_id": job["run_id"], "reserved_usd": job.get("active_reservation_usd",
                            lookup[job.get("profile", job["task"])]["max_estimated_cost_usd"])})
                    job.update(status="PENDING", run_id=None)
        checkpoint()

        pending = [job for job in manifest["jobs"] if job["status"] == "PENDING"
                   and (not pilot or job["task"] == pilot)]
        active = {}
        stop = None
        next_start = 0.0
        if not pending:
            stop = "no_unfinished_trials" if not pilot else "pilot_already_recorded"
        elif persisted_seconds >= manifest["limits"]["seconds"]:
            stop = "global_time_budget"
        elif budget(manifest)["available_usd"] + 1e-9 < lookup[pending[0].get("profile", pending[0]["task"])]["max_estimated_cost_usd"]:
            stop = "global_estimated_cost_budget"
        else:
            try:
                manifest["preflight"] = {"status": "passed", "checks": check_campaign(
                    [lookup[key] for key in dict.fromkeys(job.get("profile", job["task"]) for job in pending)]
                )}
            except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired, httpx.HTTPError) as exc:
                from .results import sanitize

                manifest["preflight"] = {"status": "failed", "detail": sanitize(str(exc))}
                stop = "infrastructure_preflight_failed"
            checkpoint()
        with ThreadPoolExecutor(concurrency) as executor:
            while pending or active:
                remaining = manifest["limits"]["seconds"] - (persisted_seconds + time.monotonic() - started)
                if pending and remaining <= 0:
                    stop = "global_time_budget"
                if not stop and pending and len(active) < concurrency and time.monotonic() >= next_start:
                    job = pending[0]
                    task = lookup[job.get("profile", job["task"])]
                    reserve = task["max_estimated_cost_usd"]
                    if reserve <= budget(manifest)["available_usd"] + 1e-9:
                        pending.pop(0)
                        job.update(status="RUNNING", run_id=uuid.uuid4().hex, active_reservation_usd=reserve)
                        manifest["scheduled_this_invocation"] += 1
                        checkpoint()
                        future = executor.submit(run_once, task, None, destination, False, run_id=job["run_id"],
                                                 timeout=min(task["timeout_seconds"], remaining))
                        active[future] = (job, reserve)
                        next_start = time.monotonic() + cooldown
                        continue
                    if not active:
                        stop = "global_estimated_cost_budget"
                if not active:
                    if stop:
                        break
                    if pending:
                        time.sleep(min(1.0, max(0, next_start - time.monotonic())))
                    continue
                ready, _ = wait(active, timeout=1, return_when=FIRST_COMPLETED)
                for future in ready:
                    job, reserve = active.pop(future)
                    result = future.result()
                    completed(job, result, reserve)
                    checkpoint()
                    print(f"{job['task']} #{job['trial']} {job['status']} {job['run_id']}", flush=True)
                    if job["failure_kind"] in {"daily_quota", "quota_exhausted"}:
                        stop = "provider_quota"
                    if result["status"] == "ENVIRONMENT_ERROR":
                        stop = ("infrastructure_failed_before_dispatch" if result.get("no_model_dispatch_confirmed")
                                else "infrastructure_failed_during_trial")
                    if job["cooldown"]:
                        next_start = max(next_start, time.monotonic() + job["cooldown"])
        for job in pending:
            job.update(status="NOT_EXECUTED", failure_reason=stop)
        if pilot and not stop and any(job["status"] == "PENDING" for job in manifest["jobs"]):
            stop = "pilot_budget_approval_required"
        for job in manifest["jobs"]:
            if job["status"] == "PENDING":
                job.update(status="NOT_EXECUTED", failure_reason=stop)
        manifest["status"] = ("PAUSED" if stop in {"infrastructure_preflight_failed",
                              "infrastructure_failed_before_dispatch", "infrastructure_failed_during_trial",
                              "pilot_budget_approval_required"}
                              else "PARTIAL" if any(job["status"] == "NOT_EXECUTED" for job in manifest["jobs"])
                              else "COMPLETE")
        manifest["stop_reason"] = stop
        checkpoint()
        return manifest


def manifest_path(result_dir: Path, name=None):
    return result_dir / "suites" / (name or (uuid.uuid4().hex + ".json"))

