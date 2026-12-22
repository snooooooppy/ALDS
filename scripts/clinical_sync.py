"""检查本地 UAT 与 Dev 的临床差异。只允许从 Dev 工作树移植单个 UAT 提交。"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UAT = "refactor-commercial"
DEV = "refactor-v2"
# 首次共同验收版本。比较两端的 Git 对象与文件模式，不按文件名永久跳过。
UAT_BASE = "feb5e11673f234fe5e826ba92a3fd6c2f02da036"
DEV_BASE = "ce17f9b37aba81608f75afd39f1d3fba38009743"
SCOPE = (
    "apps/clinical/",
    "packages/",
    "tests/api/",
    "tests/ops/",
    "tests/fixtures/",
    "tests/conftest.py",
    "tests/test_launcher.py",
    "tests/test_spreadsheet.py",
    "web/e2e/",
    ":(exclude)web/e2e/commercial-*.spec.ts",
    ":(exclude)web/e2e/workbench-isolation.spec.ts",
)


def git(*args: str, cwd: Path = ROOT) -> str:
    output = subprocess.check_output(["git", *args], cwd=cwd)
    return os.fsdecode(output).rstrip("\n")


def changes(before: str, after: str, *scope: str) -> dict[str, str]:
    raw = git("diff", "--no-renames", "--raw", "--no-abbrev", "-z", before, after, "--", *scope)
    fields = raw.split("\0")[:-1]
    return dict(zip(fields[1::2], fields[::2], strict=True))


def require_ancestor(base: str, tip: str) -> None:
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, tip], cwd=ROOT).returncode:
        raise ValueError(f"{base[:12]} 不在 {tip[:12]} 的历史中，请检查分支和历史深度")


def pending(*paths: str) -> bool:
    """检查实际检出的工作树，包括暂存、未暂存、未跟踪文件。"""
    dirty = False
    for record in git("worktree", "list", "--porcelain", "-z").split("\0\0"):
        fields = record.split("\0")
        for branch in (UAT, DEV):
            if f"branch refs/heads/{branch}" not in fields:
                continue
            path = Path(fields[0].removeprefix("worktree "))
            status = git("status", "--porcelain", "--untracked-files=all", "--", *paths, cwd=path)
            if status:
                print(f"{branch} 未提交\n{status}")
                dirty = True
    return dirty


def check(uat: str, dev: str, baseline: dict[str, str], show_diff: bool) -> int:
    current = changes(dev, uat, *SCOPE)
    drift = [p for p in current if current[p] != baseline.get(p)]
    for path, meta in current.items():
        label = "需核对" if path in drift else "基线"
        print(f"{label} {meta.split()[-1]} {path}")
    if drift:
        for label, base, tip in (("UAT", UAT_BASE, uat), ("Dev", DEV_BASE, dev)):
            history = git(
                "--literal-pathspecs",
                "log",
                "-10",
                "--format=%h %s",
                f"{base}..{tip}",
                "--",
                *drift,
            )
            if history:
                print(f"{label} 相关提交（最近 10 条）\n{history}")
    if show_diff and drift:
        subprocess.run(
            ["git", "--literal-pathspecs", "diff", "--no-renames", dev, uat, "--", *drift],
            cwd=ROOT,
            check=True,
        )
    dirty = pending(*SCOPE)
    state = "有未提交改动" if dirty else "无未提交改动"
    print(f"已知差异 {len(current) - len(drift)}，新增或变化 {len(drift)}，检查范围内{state}")
    return int(bool(drift) or dirty)


def sync(args: argparse.Namespace, uat: str, dev: str, baseline: dict[str, str]) -> None:
    if not re.fullmatch(r"[a-fA-F0-9]{7,40}", args.commit):
        raise ValueError("请提供单个 UAT 提交的十六进制 SHA")
    commit = git("rev-parse", "--verify", args.commit + "^{commit}")
    require_ancestor(commit, uat)
    parents = git("show", "-s", "--format=%P", commit).split()
    if len(parents) != 1:
        raise ValueError("仅支持单父提交，请拆分合并提交")
    parent = parents[0]
    require_ancestor(UAT_BASE, parent)
    files = changes(parent, commit)
    allowed = changes(parent, commit, *SCOPE)
    blocked = (files.keys() - allowed.keys()) | (files.keys() & baseline.keys())
    if not files or blocked:
        raise ValueError(f"空提交、混合提交或分支专属文件，请人工拆分核对 {sorted(blocked)}")
    if any(p.startswith("packages/") for p in files) and not args.include_shared:
        raise ValueError("涉及共享包，请评估商业化影响后加 --include-shared")
    print(git("show", "--stat", "--format=short", commit))
    # 必须基于相同文件版本，避免重复移植、遗漏前置提交或覆盖 Dev 修改。
    diverged = files.keys() & changes(parent, dev, *SCOPE).keys()
    if diverged:
        raise ValueError(f"Dev 起点不一致或已同步，请检查前置提交 {sorted(diverged)}")
    if not args.apply:
        print("预览通过，未写入。请在 Dev 工作树加 --apply 执行。")
        return
    if git("branch", "--show-current") != DEV or git("rev-parse", "HEAD") != dev:
        raise ValueError("只能在检出 refactor-v2 的 Dev 工作树执行")
    for path, meta in files.items():
        if meta.endswith(" A") and os.path.lexists(ROOT / path):
            raise ValueError(f"新增文件在 Dev 已存在，请先检查 {path}")
    if pending():
        raise ValueError("请先处理两个工作树的未提交改动")
    for marker in (
        "CHERRY_PICK_HEAD",
        "MERGE_HEAD",
        "REVERT_HEAD",
        "sequencer",
        "rebase-merge",
        "rebase-apply",
    ):
        if (ROOT / git("rev-parse", "--git-path", marker)).exists():
            raise ValueError(f"已有 Git 操作进行中 {marker}")
    subprocess.run(["git", "cherry-pick", "-x", commit], cwd=ROOT, check=True)
    print("已移植，请重新运行 check 和双侧回归。")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check").add_argument("--diff", action="store_true", help="显示新增差异")
    pick = commands.add_parser("sync", help="预览单个 UAT 临床提交")
    pick.add_argument("commit")
    pick.add_argument("--include-shared", action="store_true", help="允许共享包变更")
    pick.add_argument("--apply", action="store_true", help="在 Dev 创建带来源的提交")
    args = parser.parse_args()
    try:
        uat, dev = (git("rev-parse", "--verify", f"refs/heads/{b}") for b in (UAT, DEV))
        require_ancestor(UAT_BASE, uat)
        require_ancestor(DEV_BASE, dev)
        baseline = changes(DEV_BASE, UAT_BASE, *SCOPE)
        print(f"Dev {dev[:12]} → UAT {uat[:12]}（差异显示方向）")
        if args.command == "check":
            return check(uat, dev, baseline, args.diff)
        sync(args, uat, dev, baseline)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"检查或同步未完成，{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
