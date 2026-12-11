from .evaluator import load_cases, verify_candidate


def fixture_files(root, task, kind="fixtures"):
    folder = root / kind / task["id"]
    if not folder.resolve().is_relative_to(root.resolve() / kind):
        raise ValueError("Benchmark fixture directory escapes its root.")
    files = {}
    for path in sorted(folder.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Benchmark fixture contains a symlink.")
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    if not files:
        raise ValueError("Benchmark fixture is missing.")
    return files


def validate_task(root, task, baseline):
    from .evaluator import validation_candidate

    cases = load_cases(root, task)
    if task.get("origin") == "synthetic":
        reference = {**baseline, **fixture_files(root, task, "validation_fixtures")}
        broken_regression = {**reference, task["app_module"] + ".py":
                             reference[task["app_module"] + ".py"].replace(b'{"ok": True}', b'{"ok": False}')}
    else:
        reference, broken_regression = validation_candidate(baseline)

    def check(files):
        return verify_candidate(files, task, cases, lambda: False)

    base, fixed, broken = check(baseline), check(reference), check(broken_regression)
    passed = ([item["status"] for item in fixed] == ["passed"] * 3
              and base[-1]["status"] == "failed" and broken[1]["status"] == "failed")
    return {"task": task["id"], "passed": passed, "baseline": base, "reference": fixed, "regression_probe": broken}

