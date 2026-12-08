"""Python QA 共享基建：结果记录、编码/哈希、前端文本、冻结基线。

各 ``qa_*.py`` 只从这里取公共原语，断言逻辑仍保留在各自脚本中。
本模块仅依赖标准库，不进入生产运行时。
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

RESULTS: list[dict] = []

# 冻结内核（位于 prototype/ 根，内容字节不可改）
FROZEN_SHA256 = {
    "volume_sim.py": "c88e5050476d04c0c5a570aa24941f91fab04fa39bce8589e62d52a73325629b",
    "boxrec.py": "bfc1681daa08f57f57e08ab7d4039b45487811aacb6de87bba28d6f370f427dc",
    "run_volume_sim.py": "adb13eafd22d46942b326688712fb795e42c660a589f585fc81a5fd2f322f101",
}
SNAPSHOT_SHA256 = "72a9527bc8d83ce5ad61cb0918b16ee215bd9a1f6725e79bf805c68cfef5d730"
DATA_FILE_COUNT = 22


def chk(cid, name, cond, detail="", **data):
    rec = {"id": cid, "group": str(cid).split("-")[0], "name": name,
           "pass": bool(cond), "detail": str(detail)}
    if data:
        rec["data"] = data
    RESULTS.append(rec)
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jbody(raw):
    return json.loads(raw.decode("utf-8"))


def frontend_text() -> str:
    """前端全文：index.html + app.js + styles.css（供字符串包含/排除断言）。"""
    parts = []
    for name in ("index.html", "app.js", "styles.css"):
        p = ROOT / "static" / name
        if p.exists():
            parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


def assert_frozen() -> dict:
    """返回 ``{文件名: 是否与冻结基线一致}``（只读）。"""
    return {name: sha256(ROOT / name) == want
            for name, want in FROZEN_SHA256.items()}


def save_results(filename: str, **meta) -> Path:
    path = OUT / filename
    payload = {"results": RESULTS, **meta}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def summary() -> tuple[int, int]:
    passed = sum(1 for r in RESULTS if r["pass"])
    return passed, len(RESULTS)
