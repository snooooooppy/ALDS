"""进程级会话状态：示例报价可见性标记（线程安全访问）。

``EXAMPLE_QUOTES`` 是服务端唯一的内存可变状态（不落盘）。
``LOCK`` 保护它的读改写，锁只覆盖短暂状态操作，不覆盖模拟计算。
"""
from __future__ import annotations

from alds.infra.locks import global_lock

EXAMPLE_QUOTES = {"loaded": False, "excluded": set()}
LOCK = global_lock()

__all__ = ["EXAMPLE_QUOTES", "LOCK"]
