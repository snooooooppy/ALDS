"""导出用例：``/api/export`` 的全部业务编排（HTTP 层不再含计价逻辑）。

返回 ``(filename, blob)``，由接口层负责 Content-Disposition 与二进制响应。
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from alds.domain.engine import B, R
from alds.domain import costs as CC
from alds.application import workbooks as E
from alds.application.context import build_ctx
from alds.application.errors import CostSummaryMismatch
from alds.application.simulation import (
    _apply_order_releases,
    _apply_order_segments,
    _blocks,
    _cost_summary,
    _names_from_ctx,
    simulate,
)


def export_workbook(body: dict) -> tuple[str, bytes]:
    params = body.get("params") or {}
    sim = simulate(params)
    sim["anomaly_edits"] = body.get("anomaly_edits") or {}
    # v6：施加人工段约束（与 recalc 同一函数）后再算三成本，
    # 前端回传的 cost_summary 只用于比对，绝不作为数据源（A-20）
    segments = body.get("order_segments") or {}
    releases = body.get("order_releases") or {}
    if segments or releases:
        ctx, _c = build_ctx(params)
        ri = B.build_rate_index(ctx["rates"], [], [])
        _apply_order_segments(sim["result"], segments, ri, ctx, R.B.RuleConfig())
        _apply_order_releases(sim["result"], releases, ri, ctx, R.B.RuleConfig())
        sim["order_blocks"] = _blocks(
            sim["result"], ctx, _names_from_ctx(ctx), ri)
    sim["cost_summary"] = _cost_summary(sim["result"], sim.get("order_ids"))
    client_summary = body.get("cost_summary")
    if client_summary:
        mism = CC.summary_diff(client_summary, sim["cost_summary"])
        if mism:
            raise CostSummaryMismatch(mism)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "export.xlsx"
        if body.get("kind") == "appointment":
            E.appointment_workbook(p, sim,
                                   body.get("order_rows") or sim["raw_orders"])
            name = "预约单.xlsx"
        else:
            E.result_workbook(p, sim, sim["result"].get("_universe"))
            name = "模拟结果.xlsx"
        return name, p.read_bytes()


__all__ = ["export_workbook"]
