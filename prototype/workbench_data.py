"""兼容垫片：旧路径 ``workbench_data`` → :mod:`alds.adapters.order_data`。

冻结内核 ``run_volume_sim`` 在函数内 ``from workbench_data import internalize``，
必须保留本垫片（frozen seam）。
"""
import sys

from alds.adapters import order_data as _mod

sys.modules[__name__] = _mod
