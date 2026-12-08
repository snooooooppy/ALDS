"""资源/可写目录解析。

源码运行：``ROOT`` 与 ``BASE`` 都是 ``prototype/``。
PyInstaller 免安装 exe：只读资源在 ``_MEIPASS``，可写数据落在 exe 旁边。
"""
from __future__ import annotations

import sys
from pathlib import Path


def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    # alds/infra/paths.py -> alds/infra -> alds -> prototype
    return Path(__file__).resolve().parents[2]


def _writable_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return _resource_root()


ROOT = _resource_root()      # 只读资源：data/、static/、空白模板
BASE = _writable_root()      # 可写目录：uploads/、templates/、导出产物
DATA = ROOT / "data"
QUOTES_SAMPLE = DATA / "quotes_v2"
UPLOADS = BASE / "uploads"
TEMPLATES = BASE / "templates"
STATIC = ROOT / "static"
INDEX_HTML = STATIC / "index.html"
APP_JS = STATIC / "app.js"
STYLES_CSS = STATIC / "styles.css"

HTML = INDEX_HTML

__all__ = [
    "ROOT", "BASE", "DATA", "QUOTES_SAMPLE", "UPLOADS", "TEMPLATES",
    "STATIC", "INDEX_HTML", "APP_JS", "STYLES_CSS", "HTML",
]
