"""进程内锁：全局状态锁与按数据集类型的上传锁。

服务端使用 ``ThreadingHTTPServer``，所有共享可变状态都必须经这里取锁，
但锁只包住短暂的状态读写，不包住领域计算。
"""
from __future__ import annotations

import threading

_GLOBAL = threading.RLock()
_KIND_LOCKS: dict[str, threading.RLock] = {}
_GUARD = threading.Lock()


def global_lock() -> threading.RLock:
    """保护 ``EXAMPLE_QUOTES`` 等进程级会话状态。"""
    return _GLOBAL


def kind_lock(kind: str) -> threading.RLock:
    """保护单个数据集目录的上传/重置/替换。"""
    with _GUARD:
        return _KIND_LOCKS.setdefault(str(kind or ""), threading.RLock())


__all__ = ["global_lock", "kind_lock"]
