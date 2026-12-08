"""冻结算法内核门面。

``boxrec`` / ``volume_sim`` / ``run_volume_sim`` 三个文件位于 ``prototype/`` 根，
内容字节冻结（QA 以 sha256 校验）。包内代码统一从这里取用，不再分散
``import boxrec as B`` / ``import volume_sim as V``。

注意：``run_volume_sim`` 既有的 ``common`` / ``make_volume_data`` /
``workbench_data`` 顶层或函数内 import 由根名兼容垫片承接（frozen seam），
本模块不改变该事实。
"""
from __future__ import annotations

import boxrec as B
import run_volume_sim as R
import volume_sim as V

canonical_json = V.canonical_json

__all__ = ["B", "V", "R", "canonical_json"]
