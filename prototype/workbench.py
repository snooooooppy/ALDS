"""箱型推荐工作台 · 兼容入口。

实现已迁移到 ``alds`` 包（分层结构见 ``prototype/ARCHITECTURE.md``）。
本文件只保留旧顶层命名空间与 ``python workbench.py`` 启动方式，供
``启动工作台.bat`` 与既有 QA 脚本零改动使用。
"""
from __future__ import annotations

from alds.compat.workbench_api import *  # noqa: F401,F403
from alds.compat.workbench_api import __all__ as _compat_all
from alds.compat.workbench_api import main as _main

__all__ = list(_compat_all)


if __name__ == "__main__":
    raise SystemExit(_main())
