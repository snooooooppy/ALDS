"""兼容垫片：旧路径 ``common`` → :mod:`alds.infra.tables`。

使用 ``sys.modules`` 别名而非 ``from ... import *``，以保留模块身份、
私有符号与全局常量，确保冻结内核与旧脚本的 ``import common`` 行为不变。
"""
import sys

from alds.infra import tables as _mod

sys.modules[__name__] = _mod
