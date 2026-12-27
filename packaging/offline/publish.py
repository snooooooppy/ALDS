"""Publish one verified offline build from the UAT worktree."""

import argparse
import hashlib
import re
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
SSH = ["-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=15"]
FULL = "alds-office-ubuntu24.04-amd64.tar.gz"


def local_setting(key: str) -> str:
    result = subprocess.run(
        ["git", "config", "--local", "--get", f"alds.{key}"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


HOST = local_setting("publishHost")
PUBLIC = local_setting("publishBase").rstrip("/") + "/"
DEST = local_setting("publishDir").rstrip("/")


def digest(file: Path) -> str:
    if file.is_symlink() or not file.is_file() or not file.stat().st_size:
        raise ValueError(f"缺少有效交付文件 {file}")
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def collect(dist: Path, version: str, temp: Path) -> dict[Path, str]:
    if not re.fullmatch(r"P[0-9]+-[0-9a-f]{7,40}", version):
        raise ValueError("版本格式应为 P8-13fd677 或相同格式的阶段和提交号")
    phase, commit = version.split("-")
    folder = dist / version
    if folder.is_symlink() or dist.is_symlink():
        raise ValueError("构建目录不能是符号链接")
    guide = folder / "升级说明.md"
    patches = set(folder.glob("ALDS-*.tar.gz"))
    if guide.exists() and not patches:
        # Earlier releases kept the patch under dist/ alongside its unpacked copy.
        for name in re.findall(r"ALDS-[A-Za-z0-9_.-]+\.tar\.gz", guide.read_text()):
            patch = dist / name
            note = dist / name.removeprefix("ALDS-").removesuffix(".tar.gz") / "更新说明.md"
            if not note.is_file() or digest(note) != digest(guide):
                raise ValueError(f"请将本版增量包及校验文件归档到 {folder}")
            patches.add(patch)
    if patches and not guide.exists():
        raise ValueError("增量包需要同版本升级说明.md")
    full = folder / FULL
    if not full.exists() and not patches:
        full = dist / FULL
    files: dict[Path, str] = {}

    def add_package(package: Path) -> None:
        checksum = package.with_name(package.name + ".sha256")
        files[package] = digest(package)
        files[checksum] = digest(checksum)
        if checksum.read_text().split() != [files[package], package.name]:
            raise ValueError(f"校验值或文件名不符 {checksum}")

    if full.exists():
        add_package(full)
        with tarfile.open(full, "r:gz") as archive:

            def read(name: str) -> bytes:
                member = archive.getmember("alds-offline/" + name)
                if not member.isfile() or member.size > 1024 * 1024:
                    raise ValueError(f"包内文件异常 {name}")
                stream = archive.extractfile(member)
                if stream is None:
                    raise ValueError(f"缺少包内文件 {name}")
                return stream.read()

            release = read("RELEASE.txt").decode().partition("\n")[0].split()
            if (
                len(release) != 5
                or release[:3] != ["ALDS", "UAT", phase]
                or not re.fullmatch(r"[0-9a-f]{40}", release[3])
                or not release[3].startswith(commit)
                or release[4] != "linux/amd64"
            ):
                raise ValueError(f"完整包与 {version} 不匹配，请先归档本次构建")
            if not (folder / "升级说明.md").exists():
                readme = temp / "README.md"
                readme.write_bytes(read("README.md"))
                files[readme] = digest(readme)

    for patch in sorted(patches):
        if not re.fullmatch(rf"ALDS-{phase}-[A-Za-z0-9_.-]+\.tar\.gz", patch.name):
            raise ValueError(f"增量包命名或阶段错误 {patch.name}")
        add_package(patch)
    if not files:
        raise ValueError(f"没有找到 {version} 的部署包")
    for doc in [guide, folder / "验收清单.md"]:
        if doc.exists() or patches:
            files[doc] = digest(doc)
    return files


def remote(script: str) -> str:
    return subprocess.check_output(["ssh", *SSH, HOST, "bash -se"], input=script, text=True).strip()


def publish(version: str, files: dict[Path, str]) -> None:
    if not re.fullmatch(r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*", HOST):
        raise ValueError("请在本地 Git 配置中设置 alds.publishHost")
    if not re.fullmatch(r"/[a-zA-Z0-9/_-]+", DEST):
        raise ValueError("请在本地 Git 配置中设置 alds.publishDir")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9/_-]*/", PUBLIC):
        raise ValueError("请在本地 Git 配置中设置 alds.publishBase")
    # Only validated basenames enter the remote checksum list.
    target = f"{DEST}/{version}"
    sums = "".join(f"{value}  {file.name}\n" for file, value in files.items())
    verify = f"""test "$(find . -mindepth 1 -maxdepth 1 | wc -l)" -eq {len(files)}
test "$(find . -maxdepth 1 -type f | wc -l)" -eq {len(files)}
sha256sum --strict --status -c - <<'SUMS'
{sums}SUMS
"""
    stage = remote(f"""if test -e {target}; then
    cd {target}
    {verify}
    echo verified
else
    umask 077
    mktemp -d "$HOME/alds-upload.XXXXXXXX"
fi""")
    if stage == "verified":
        return
    if not re.fullmatch(r"/home/[a-zA-Z0-9_.-]+/alds-upload\.[A-Za-z0-9]{8}", stage):
        raise ValueError("服务器未返回有效的临时目录")
    try:
        subprocess.run(["scp", *SSH, *files, f"{HOST}:{stage}/"], check=True)
        remote(f"""cd {stage}
{verify}
chmod 644 ./*
chmod 755 .
mv -Tn {stage} {target}
test ! -d {stage}
""")
    except BaseException:
        names = shlex.join([f"{stage}/{p.name}" for p in files])
        remote(f"if test -d {stage}; then rm -f -- {names}; rmdir {stage}; fi")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="校验并发布 ALDS UAT 离线部署包")
    parser.add_argument("version", nargs="?", help="默认 P8-当前提交前7位")
    parser.add_argument("--dry-run", action="store_true", help="仅本地校验和预览")
    args = parser.parse_args()
    version = (
        args.version
        or "P8-" + subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True)[:7]
    )
    with TemporaryDirectory() as tmp:
        files = collect(ROOT / "dist", version, Path(tmp))
        base = (PUBLIC if PUBLIC != "/" else "./") + version + "/"
        links = {p: base + quote(p.name) for p in files}
        if args.dry_run:
            print("本地预检通过，以下为预览，未联网发布")
        else:
            publish(version, files)
            for url in [base, *links.values()]:
                status = subprocess.check_output(
                    [
                        "curl",
                        "-fsSI",
                        "--max-time",
                        "20",
                        "--retry",
                        "2",
                        "-o",
                        "/dev/null",
                        "-w",
                        "%{http_code}",
                        url,
                    ],
                    text=True,
                )
                if status != "200":
                    raise ValueError(f"公网验证失败 {status} {url}")
        print(f"[{version}]({base})")
        for file, url in links.items():
            print(f"- [{file.name}]({url})")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        sys.exit(f"发布检查失败，请核对构建、网络和同版文件是否一致。{exc}")
