"""在隔离临时目录复跑冻结原型验收，记录实际结果与产物哈希。

用法：uv run python scripts/capture_prototype_baseline.py
输出：tests/regression/baseline/prototype-baseline.json
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOTYPE = ROOT / "prototype"
REPORT = ROOT / "tests" / "regression" / "baseline" / "prototype-baseline.json"
SCRIPTS = ("run_demo.py", "run_volume_sim.py", "verify_extensibility.py")
IGNORE = shutil.ignore_patterns("__pycache__", "output", "uploads", "templates")
SUMMARY = re.compile(r"通过\s*(\d+)\s*/\s*(\d+)")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(workdir: Path, script: str) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, script],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    match = SUMMARY.search(completed.stdout)
    stdout = completed.stdout.replace(str(workdir), "<prototype>")
    stderr = completed.stderr.replace(str(workdir), "<prototype>")
    return {
        "script": script,
        "exit_code": completed.returncode,
        "passed": int(match.group(1)) if match else None,
        "total": int(match.group(2)) if match else None,
        "stdout_tail": stdout.strip().splitlines()[-8:],
        "stderr_tail": stderr.strip().splitlines()[-8:],
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="alds-baseline-") as tmp:
        workdir = Path(tmp) / "prototype"
        shutil.copytree(PROTOTYPE, workdir, ignore=IGNORE)

        runs = [_run(workdir, script) for script in SCRIPTS]
        artifacts = {
            str(path.relative_to(workdir)): _sha256(path)
            for path in sorted(workdir.rglob("*"))
            if path.is_file()
            and ("output" in path.parts or path.suffix.lower() in {".html", ".xlsx", ".csv"})
        }

    report = {
        "captured_at": datetime.now(UTC).isoformat(),
        "python": sys.version.split()[0],
        "runs": runs,
        "artifacts": artifacts,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    failed = [run for run in runs if run["exit_code"] != 0]
    for run in runs:
        print(f"{run['script']}: exit={run['exit_code']} assertions={run['passed']}/{run['total']}")
    print(f"report: {REPORT}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
