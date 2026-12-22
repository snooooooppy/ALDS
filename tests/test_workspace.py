"""Guard runtime boundaries while the test suite exercises both applications."""

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_backend_import_boundaries() -> None:
    for folder, forbidden in (
        ("apps/clinical/backend/src", {"transport_optimizer", "commercial", "alds_integration"}),
        ("apps/commercial/backend/src", {"alds", "alds_integration"}),
        ("commercial-logistics/src", {"alds", "alds_packing", "alds_spreadsheet"}),
        ("packages/python", {"alds", "alds_integration", "commercial", "transport_optimizer"}),
    ):
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                else:
                    continue
                assert all(m.split(".")[0] not in forbidden for m in modules), path


def test_no_package_depends_on_a_workbench() -> None:
    manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    for pattern in manifest["workspaces"]:
        for path in ROOT.glob(pattern + "/package.json"):
            package = json.loads(path.read_text(encoding="utf-8"))
            for group in ("dependencies", "peerDependencies", "devDependencies"):
                assert not {"@alds/clinical", "@alds/commercial", "@alds/portal"}.intersection(
                    package.get(group, {})
                ), path
