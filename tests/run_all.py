"""一键执行后端与前端全部测试/质量门禁。

用法：
    uv run python tests/run_all.py
    uv run python tests/run_all.py --backend-only
    uv run python tests/run_all.py --frontend-only
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(label: str, command: list[str]) -> None:
    print(f"\n=== {label} ===")
    cwd = ROOT / "web" if command[0] == "npm" else ROOT
    subprocess.run(command, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="执行 ALDS 全部测试")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--backend-only", action="store_true")
    scope.add_argument("--frontend-only", action="store_true")
    args = parser.parse_args()

    backend = not args.frontend_only
    frontend = not args.backend_only

    try:
        if backend:
            _run(
                "ruff format",
                [
                    "uv",
                    "run",
                    "ruff",
                    "format",
                    "--check",
                    "apps",
                    "infrastructure/integration",
                    "packages/python",
                    "tests",
                    "scripts",
                ],
            )
            _run(
                "ruff check",
                [
                    "uv",
                    "run",
                    "ruff",
                    "check",
                    "apps",
                    "infrastructure/integration",
                    "packages/python",
                    "tests",
                    "scripts",
                ],
            )
            _run("mypy", ["uv", "run", "mypy"])
            _run("pytest", ["uv", "run", "pytest"])
        if frontend:
            _run("prettier", ["npm", "run", "format:check"])
            _run("eslint", ["npm", "run", "lint"])
            _run("tsc", ["npm", "run", "typecheck"])
            _run("vitest", ["npm", "run", "test"])
            _run("build", ["npm", "run", "build"])
            _run("api check", ["npm", "run", "api:check"])
    except subprocess.CalledProcessError as exc:
        print(f"\n执行失败：{exc}")
        return 1

    print("\n全部检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
