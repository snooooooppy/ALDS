"""端到端等价：把原型五个领域模块替换为 alds.domain 后重新跑演示与自检。

做法：复制一份原型到临时目录，把 boxrec/volume_sim/v5_schema/workbench_cost/
v5_adapter 替换为指向 alds.domain 的 shim，再与原始原型比较：
- run_demo / run_volume_sim 的批次快照 sha256
- workbench.selftest() 的全部断言结果与快照
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTOTYPE = ROOT / "prototype"
IGNORE = shutil.ignore_patterns("__pycache__", "output", "uploads", "templates")
SHIMS = {
    "boxrec.py": "engine",
    "volume_sim.py": "packing",
    "v5_schema.py": "schema",
    "workbench_cost.py": "costs",
    "v5_adapter.py": "adjustments",
}
SHA = re.compile(r"批次快照 sha256[:：]\s*([0-9a-f]{64})", re.IGNORECASE)

SELFTEST_CODE = """
import json
import workbench

data = workbench.selftest()
projection = {
    "passed": data["passed"],
    "total": data["total"],
    "backup_passed": data["backup_passed"],
    "backup_total": data["backup_total"],
    "snapshot": data["snapshot_sha256"],
    "checks": [[c["name"], bool(c["pass"])] for c in data["checks"]],
    "backup": [[c.get("id"), bool(c.get("pass"))] for c in data["backup_checks"]],
    "demo": data["demo"],
    "ext": data["extensibility"],
    "v6": data["v6"],
    "v7": data["v7"],
}
print("SELFTEST_JSON:" + json.dumps(projection, ensure_ascii=False, sort_keys=True, default=str))
"""


def _prepare(target: Path, shimmed: bool) -> None:
    shutil.copytree(PROTOTYPE, target, ignore=IGNORE)
    if not shimmed:
        return
    for filename, module in SHIMS.items():
        (target / filename).write_text(
            "import sys\n"
            f"from alds.domain import {module} as _impl\n"
            "sys.modules[__name__] = _impl\n",
            encoding="utf-8",
        )


def _run(script: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, script],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def _snapshot(completed: subprocess.CompletedProcess[str], label: str) -> str:
    assert completed.returncode == 0, f"{label} 失败:\n{completed.stderr[-3000:]}"
    found = SHA.findall(completed.stdout)
    assert found, f"{label} 未输出批次快照:\n{completed.stdout[-3000:]}"
    return found[-1]


def _selftest(cwd: Path) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, "-c", SELFTEST_CODE],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-3000:]
    for line in completed.stdout.splitlines():
        if line.startswith("SELFTEST_JSON:"):
            return json.loads(line[len("SELFTEST_JSON:") :])
    raise AssertionError(completed.stdout[-3000:])


def _check_pairs(value: object) -> list[list[object]]:
    """递归提取 {name, pass} 断言对，忽略可能包含路径/集合序的 detail。"""
    pairs: list[list[object]] = []
    if isinstance(value, dict):
        if "name" in value and "pass" in value:
            pairs.append([str(value["name"]), bool(value["pass"])])
        for item in value.values():
            pairs.extend(_check_pairs(item))
    elif isinstance(value, list):
        for item in value:
            pairs.extend(_check_pairs(item))
    return pairs


def _comparable(projection: dict[str, object]) -> dict[str, object]:
    return {
        "passed": projection["passed"],
        "total": projection["total"],
        "backup_passed": projection["backup_passed"],
        "backup_total": projection["backup_total"],
        "snapshot": projection["snapshot"],
        "demo": projection["demo"],
        "ext": projection["ext"],
        "checks": _check_pairs(projection),
    }


def test_ported_domain_matches_frozen_prototype_end_to_end() -> None:
    with tempfile.TemporaryDirectory(prefix="alds-parity-") as tmp:
        old_dir = Path(tmp) / "old"
        new_dir = Path(tmp) / "new"
        _prepare(old_dir, shimmed=False)
        _prepare(new_dir, shimmed=True)

        for script in ("run_demo.py", "run_volume_sim.py"):
            old = _run(script, old_dir)
            new = _run(script, new_dir)
            assert _snapshot(old, f"原型 {script}") == _snapshot(new, f"迁移 {script}")

        assert _comparable(_selftest(old_dir)) == _comparable(_selftest(new_dir))
