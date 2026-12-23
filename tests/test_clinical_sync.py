"""在临时 Git 仓库验证临床差异检查与移植，完全隔离开发者的两个工作树。"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def commit(root: Path, changes: dict[str, str]) -> str:
    for name, text in changes.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "fixture")
    return git(root, "rev-parse", "HEAD")


def run(root: Path, *args: str, code: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "run.py", *args], cwd=root, capture_output=True, text=True
    )
    assert result.returncode == code, result.stdout + result.stderr
    return result.stdout + result.stderr


CLINICAL = "apps/clinical/新 功能.py"
ENTRY = "apps/clinical/entry.py"


@pytest.fixture
def pair(tmp_path: Path) -> tuple[Path, Path]:
    dev, uat = tmp_path / "dev", tmp_path / "uat"
    dev.mkdir()
    git(dev, "init", "-q", "-b", "refactor-v2")
    git(dev, "config", "user.name", "Tester")
    git(dev, "config", "user.email", "test@example.invalid")
    git(dev, "config", "commit.gpgsign", "false")
    (dev / "scripts").mkdir()
    shutil.copy(Path(__file__).parents[1] / "scripts/clinical_sync.py", dev / "scripts")
    base = commit(dev, {ENTRY: "dev", ".gitignore": "__pycache__/\n"})
    git(dev, "worktree", "add", "-qb", "codex/clinical-multi-user", str(uat))
    version = commit(uat, {"infrastructure/integration/uat.py": "uat"})
    runner = (
        "from scripts import clinical_sync as c\n"
        f"c.DEV_BASE = {base!r}\nc.UAT_BASE = {version!r}\n"
        "raise SystemExit(c.main())\n"
    )
    for folder in (dev, uat):
        commit(folder, {"run.py": runner})
    return dev, uat


def test_round_trip(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    assert "差异 0" in run(dev, "check")
    start = git(dev, "rev-parse", "HEAD")
    source = commit(uat, {CLINICAL: "feature", "tests/api/test_example.py": "test"})
    assert CLINICAL in run(dev, "check", "--diff", code=1)
    run(uat, "sync", source)
    run(uat, "sync", source, "--apply", code=2)
    assert git(dev, "rev-parse", "HEAD") == start
    run(dev, "sync", source, "--apply")
    assert source in git(dev, "log", "-1", "--format=%B")
    assert (dev / ENTRY).read_text() == "dev"
    run(dev, "check")
    run(dev, "sync", source, "--apply", code=2)


def test_entry_change_is_checked_and_syncable(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    sha = commit(uat, {ENTRY: "changed"})
    assert "需核对" in run(dev, "check", code=1)
    run(dev, "sync", sha, "--apply")
    run(dev, "check")


@pytest.mark.parametrize(
    "path",
    [
        "apps/portal/src/PortalSession.tsx",
        "scripts/build_initial_data.py",
        "docs/master-data/geo.csv",
        "docs/template/预约单模版.xlsx",
    ],
)
def test_shared_portal_and_inputs(pair: tuple[Path, Path], path: str) -> None:
    dev, uat = pair
    sha = commit(uat, {path: "shared"})
    assert path in run(dev, "check", code=1)
    run(dev, "sync", sha, "--apply")
    run(dev, "check")


def test_history_anchor_cannot_hide_drift(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    sha = commit(uat, {ENTRY: "different"})
    runner = dev / "run.py"
    runner.write_text(
        runner.read_text().replace("raise SystemExit", f"c.UAT_BASE = {sha!r}\nraise SystemExit")
    )
    assert ENTRY in run(dev, "check", code=1)


@pytest.mark.parametrize(
    "path",
    [
        "tests/integration/local.py",
        "web/e2e/integration/portal.spec.ts",
        "apps/portal/src/useCommercialReady.ts",
    ],
)
def test_integration_is_branch_specific(pair: tuple[Path, Path], path: str) -> None:
    dev, uat = pair
    sha = commit(uat, {path: "local"})
    run(dev, "check")
    run(dev, "sync", sha, "--apply", code=2)


def test_shared_package_and_dirty_worktrees(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    sha = commit(uat, {"packages/python/common.py": "shared"})
    run(dev, "sync", sha, "--apply", code=2)
    for folder in (dev, uat):
        new_file = folder / "apps/clinical/new"
        new_file.touch()
        assert "未提交" in run(dev, "check", code=1)
        run(dev, "sync", sha, "--include-shared", "--apply", code=2)
        new_file.unlink()
    run(dev, "sync", sha, "--include-shared", "--apply")
    run(dev, "check")


def test_mixed_and_diverged_changes_are_refused(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    mixed = commit(uat, {CLINICAL: "a", "commercial-logistics/web.py": "unrelated"})
    run(dev, "sync", mixed, "--apply", code=2)
    followup = commit(uat, {CLINICAL: "b"})
    run(dev, "sync", followup, "--apply", code=2)
    own = commit(dev, {CLINICAL: "dev"})
    run(dev, "sync", own, "--apply", code=2)
    run(dev, "sync", followup, "--apply", code=2)
    assert git(dev, "rev-parse", "HEAD") == own


def test_dirty_without_committed_drift_and_deletion(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    (dev / ENTRY).write_text("local")
    run(uat, "check", code=1)
    git(dev, "add", ENTRY)
    run(uat, "check", code=1)
    git(dev, "restore", "--staged", "--worktree", ENTRY)
    run(dev, "check")
    sha = commit(uat, {CLINICAL: "example"})
    run(dev, "sync", sha, "--apply")
    (uat / CLINICAL).unlink()
    deletion = commit(uat, {})
    assert deletion[:7] in run(dev, "check", code=1)
    run(dev, "sync", deletion, "--apply")
    assert not (dev / CLINICAL).exists()
    run(dev, "check")


def test_pre_migration_and_cross_boundary_rename(pair: tuple[Path, Path]) -> None:
    dev, uat = pair
    run(dev, "sync", git(uat, "rev-parse", "HEAD~1"), "--apply", code=2)
    sha = commit(uat, {"commercial-logistics/old.py": "private"})
    git(uat, "mv", "commercial-logistics/old.py", CLINICAL)
    moved = commit(uat, {})
    run(dev, "sync", moved, "--apply", code=2)
    assert sha != moved
    assert not (dev / CLINICAL).exists()
