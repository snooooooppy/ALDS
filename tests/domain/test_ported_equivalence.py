"""锁定未变更的领域定义，新契约的差异由 API 回归测试覆盖。"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROTOTYPE = ROOT / "prototype"
DOMAIN = ROOT / "src" / "alds" / "domain"

PAIRS = [
    ("boxrec.py", "engine.py"),
    ("volume_sim.py", "packing.py"),
    ("v5_schema.py", "schema.py"),
    ("workbench_cost.py", "costs.py"),
    ("v5_adapter.py", "adjustments.py"),
]


def _definitions(source: str) -> dict[str, str]:
    tree = ast.parse(source)
    result: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            result[node.name] = ast.dump(node, include_attributes=False)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    result[target.id] = ast.dump(node, include_attributes=False)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            result[node.target.id] = ast.dump(node, include_attributes=False)
    return result


@pytest.mark.parametrize(("prototype_file", "domain_file"), PAIRS)
def test_ported_definitions_match_prototype(prototype_file: str, domain_file: str) -> None:
    prototype_defs = _definitions((PROTOTYPE / prototype_file).read_text(encoding="utf-8"))
    domain_defs = _definitions((DOMAIN / domain_file).read_text(encoding="utf-8"))

    missing = sorted(prototype_defs.keys() - domain_defs.keys())
    changed = sorted(
        name
        for name, dumped in prototype_defs.items()
        if name in domain_defs and domain_defs[name] != dumped
    )

    assert not missing, f"{domain_file} 迁移遗漏: {missing}"
    # Exact capacity comparisons and combined-contact imports intentionally diverge.
    expected = {
        "engine.py": ["norm_zone_token"],  # Exact names in the transport zone dictionary.
        "packing.py": ["_plan_usable"],
        "schema.py": ["normalize_order_header", "split_backup"],
    }
    assert changed == expected.get(domain_file, []), f"{domain_file} 迁移改变了定义: {changed}"
