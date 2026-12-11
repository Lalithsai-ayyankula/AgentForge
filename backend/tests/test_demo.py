import subprocess
import sys
from pathlib import Path


def test_protected_demo_suite_distinguishes_baseline_and_fix(tmp_path):
    root = Path(__file__).resolve().parents[2]
    check_dir = tmp_path / "checks"
    check_dir.mkdir()
    target = check_dir / "test_inventory.py"
    target.write_bytes((root / "checks" / target.name).read_bytes())
    source = tmp_path / "demo-repository"
    source.mkdir()
    original = (root / "demo-repository" / "inventory.py").read_text()
    candidate = source / "inventory.py"
    candidate.write_text(original)
    baseline = subprocess.run([sys.executable, str(target)], capture_output=True, text=True, timeout=20, check=False)
    assert baseline.returncode == 1
    assert "failures=2" in baseline.stderr
    candidate.write_text(original.replace("ITEMS[:limit]", "ITEMS[offset:offset + limit]"))
    fixed = subprocess.run([sys.executable, str(target)], capture_output=True, text=True, timeout=20, check=False)
    assert fixed.returncode == 0, fixed.stderr
    assert "Ran 3 tests" in fixed.stderr

