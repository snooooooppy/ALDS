"""文件系统原语：文件名净化、编码解码、上传目录与列表。"""
from __future__ import annotations

import re
from pathlib import Path

from alds.infra.paths import UPLOADS

def _safe_name(name):
    name = Path(str(name)).name
    return (re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", name)[:120] or "upload.csv")


def _decode_csv(raw):
    for enc in ("utf-8-sig", "gb18030", "utf-8", "latin-1"):
        try:
            return raw.decode(enc).lstrip("\ufeff")
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _kind_dir(kind):
    d = UPLOADS / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_uploads(kind):
    return sorted([p for p in _kind_dir(kind).iterdir() if p.is_file()
                   and not p.name.startswith("_pending_")
                   and p.suffix.lower() in (".csv", ".xlsx")],
                  key=lambda p: p.name)
