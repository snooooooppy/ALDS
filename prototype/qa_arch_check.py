"""分层依赖守卫：AST 扫描 ``alds/**/*.py`` 的模块级 import。

只检查模块顶层 import（函数内延迟导入属于显式边界，不在此拦截）。
违例打印 [FAIL] 并以非 0 退出。
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PKG = ROOT / "alds"

LEGACY_NAMES = {
    "common", "v5_schema", "v5_adapter", "workbench", "workbench_data",
    "workbench_cost", "workbench_blocks", "workbench_export", "workbench_samples",
    "run_demo", "verify_extensibility", "make_data", "make_volume_data",
}
FROZEN_NAMES = {"boxrec", "volume_sim", "run_volume_sim"}

RULES = {
    "infra": {"forbidden_pkg": {"alds.domain", "alds.adapters",
                                "alds.application", "alds.interface"}},
    "domain": {"forbidden_pkg": {"alds.adapters", "alds.application", "alds.interface"},
               "allow_top": FROZEN_NAMES},
    "adapters": {"forbidden_pkg": {"alds.application", "alds.interface"},
                 "forbid_top": set()},
    "application": {"forbidden_pkg": {"alds.interface"},
                    "forbid_top": LEGACY_NAMES},
    "interface": {"forbidden_pkg": set(), "forbid_top": LEGACY_NAMES},
}


def layer_of(path: Path) -> str | None:
    rel = path.relative_to(PKG).parts
    return rel[0] if len(rel) > 1 and rel[0] in RULES else None


def top_imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module or "", node.lineno


def main() -> int:
    failures = 0
    checked = 0
    for path in sorted(PKG.rglob("*.py")):
        layer = layer_of(path)
        if layer is None:
            continue
        rule = RULES[layer]
        for mod, lineno in top_imports(path):
            checked += 1
            bad = None
            for pkg in rule.get("forbidden_pkg", ()):
                if mod == pkg or mod.startswith(pkg + "."):
                    bad = f"{layer} 禁止依赖 {pkg}"
                    break
            if bad is None and mod in rule.get("forbid_top", ()):
                bad = f"{layer} 禁止模块级导入旧顶层名 {mod}"
            if bad is None and mod in FROZEN_NAMES and mod not in rule.get("allow_top", ()):
                bad = f"冻结内核只能经 alds.domain.engine 使用，禁止直接 import {mod}"
            if bad:
                failures += 1
                print(f"  [FAIL] {path.relative_to(ROOT)}:{lineno} {bad}")
    if failures:
        print(f"\n分层守卫: {failures} 处违例（共检查 {checked} 条模块级 import）")
        return 1
    print(f"  [PASS] 分层守卫: {checked} 条模块级 import 全部符合依赖方向")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
