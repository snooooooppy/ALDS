"""Windows 免安装包构建：前端构建 → PyInstaller onedir → zip + sha256 + 依赖清单。"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "windows"
RELEASE = ROOT / "dist" / "release"
SPEC = ROOT / "packaging" / "windows" / "alds.spec"
WEB_DIST = ROOT / "web" / "dist"


def _version() -> str:
    sys.path.insert(0, str(ROOT / "apps/clinical/backend/src"))
    from alds import __version__

    return __version__


def _run(command: list[str], cwd: Path = ROOT) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def _third_party_notices() -> str:
    lines = ["ALDS 第三方依赖清单（构建时自动生成）", ""]
    package_lock = ROOT / "package-lock.json"
    if package_lock.is_file():
        data = json.loads(package_lock.read_text(encoding="utf-8"))
        packages = data.get("packages")
        lines.append("[npm]")
        if isinstance(packages, dict):
            for name, info in sorted(packages.items()):
                if not name.startswith("node_modules/"):
                    continue
                version = info.get("version") if isinstance(info, dict) else None
                lines.append(f"- {name.removeprefix('node_modules/')} {version or ''}".rstrip())
        lines.append("")
    uv_lock = ROOT / "uv.lock"
    if uv_lock.is_file():
        lines.append("[python]")
        name = None
        for line in uv_lock.read_text(encoding="utf-8").splitlines():
            if line.startswith("name = "):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("version = ") and name:
                version = line.split("=", 1)[1].strip().strip('"')
                lines.append(f"- {name} {version}")
                name = None
        lines.append("")
    for path in sorted((SPEC.parent / "licenses").glob("*.txt")):
        lines.extend([f"[{path.stem}]", path.read_text(encoding="utf-8")])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 ALDS Windows 免安装包")
    parser.add_argument("--skip-web-build", action="store_true")
    parser.add_argument("--allow-non-windows", action="store_true")
    args = parser.parse_args()

    if platform.system() != "Windows" and not args.allow_non_windows:
        print("PyInstaller 不能跨平台生成 Windows exe；请在 Windows 或 GitHub Actions 上运行。")
        return 2

    if not args.skip_web_build:
        _run(["npm", "ci"], cwd=ROOT / "web")
        _run(["npm", "run", "build"], cwd=ROOT / "web")
    if not (WEB_DIST / "index.html").is_file():
        raise SystemExit("web/dist 不存在，请先构建前端")

    BUILD.mkdir(parents=True, exist_ok=True)
    _run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(BUILD),
            "--workpath",
            str(BUILD / "work"),
            str(SPEC),
        ]
    )

    app_dir = BUILD / "ALDS"
    if not app_dir.is_dir():
        raise SystemExit(f"未找到 PyInstaller 输出：{app_dir}")

    version = _version()
    release_dir = RELEASE / f"ALDS-v{version}-windows-x64"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    shutil.copytree(app_dir, release_dir)
    (release_dir / "使用说明.txt").write_text(
        "ALDS 临床冷链箱型智能推荐工作台\n\n"
        "1. 双击 ALDS.exe 启动，浏览器会自动打开本机页面。\n"
        "2. 仅监听 127.0.0.1，不联网、不需要安装 Python/Node.js。\n"
        "3. 退出应用后，当次订单与模拟结果会清除；基础数据保存在 %LOCALAPPDATA%\\ALDS。\n",
        encoding="utf-8",
    )
    (release_dir / "版本说明.md").write_text(
        f"# ALDS v{version}\n\n本版本为 Windows x64 免安装包，内置 Python 运行时。\n",
        encoding="utf-8",
    )
    (release_dir / "THIRD-PARTY-NOTICES.txt").write_text(
        _third_party_notices(), encoding="utf-8"
    )

    RELEASE.mkdir(parents=True, exist_ok=True)
    zip_path = RELEASE / f"ALDS-v{version}-windows-x64.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(release_dir.rglob("*")):
            archive.write(path, path.relative_to(RELEASE))
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (zip_path.parent / f"{zip_path.name}.sha256").write_text(
        f"{digest}  {zip_path.name}\n", encoding="utf-8"
    )
    print(zip_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
