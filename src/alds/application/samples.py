"""示例数据 seed：导入打包的主数据与订单，按内容哈希幂等。"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.orm import Session

from alds.adapters.persistence.repositories import append_audit
from alds.adapters.spreadsheets.backup import split_backup
from alds.adapters.spreadsheets.parsers import parse_dataset
from alds.application.batch_inputs import build_inputs
from alds.application.datasets import import_dataset
from alds.config import ROOT
from alds.domain.engine import run_batch
from alds.domain.errors import DomainError
from alds.domain.rules import BatchParams, RuleConfig
from alds.domain.serialization import result_to_dict

SAMPLE_DIR = ROOT / "samples" / "master"
SAMPLES: tuple[tuple[str, str], ...] = (
    ("quotes", "quotes_S1.csv"),
    ("quotes", "quotes_S2.csv"),
    ("geo", "geo.csv"),
    ("pv", "pv.csv"),
    ("cap", "cap.csv"),
    ("region", "region.csv"),
    ("zones", "zones.csv"),
    ("allowed_boxes", "allowed.csv"),
    ("volume_map", "volume_map.csv"),
    ("orders", "orders.csv"),
    ("packing", "packing.csv"),
)


def sample_files(scenario: str) -> tuple[tuple[str, str], ...]:
    if scenario == "full":
        return tuple(
            (kind, "orders_50.csv" if kind == "orders" else filename)
            for kind, filename in SAMPLES
        ) + (("quotes", "quotes_S3.xlsx"),)
    return SAMPLES


def load_samples(
    db: Session, *, actor: int, scenario: str = "standard", kinds: Iterable[str] | None = None
) -> dict[str, list[int]]:
    if not SAMPLE_DIR.is_dir():
        raise DomainError("SAMPLE_MISSING", f"示例目录不存在：{SAMPLE_DIR}", status=500)
    versions: dict[str, list[int]] = {}
    selected = set(kinds) if kinds is not None else None
    for kind, filename in sample_files(scenario):
        if selected is not None and kind not in selected:
            continue
        path = SAMPLE_DIR / filename
        if not path.exists():
            if kind == "packing":
                continue
            raise DomainError("SAMPLE_MISSING", f"示例文件缺失：{filename}", status=500)
        outcome = import_dataset(
            db,
            kind=kind,
            filename=filename,
            content=path.read_bytes(),
            uploaded_by=actor,
        )
        versions.setdefault(kind, []).append(outcome.version.id)
    append_audit(
        db,
        actor=actor,
        action="sample.load",
        object_type="dataset",
        object_id="samples",
        after={"versions": versions},
    )
    return versions


def sample_diagnostics() -> dict:
    """在内置示例上运行当前版本的规则，不写入工作区。"""
    data: dict[str, list[dict]] = {}
    for kind, filename in sample_files("full"):
        parsed = parse_dataset(kind, filename, (SAMPLE_DIR / filename).read_bytes())
        data.setdefault(kind, []).extend(parsed.rows)

    config = RuleConfig()
    inputs = build_inputs(data, BatchParams())
    result = run_batch(inputs, config)
    repeated = run_batch(inputs, config)
    scoped = run_batch(build_inputs(data, BatchParams(supplier_ids=("S2",))), config)
    costs = result.cost_summary
    backup = split_backup("联系人：张三 13800138000")
    cases = (
        ("示例订单识别", len(data["orders"]) == 64 and len(result.order_ids) == 50),
        ("三家供应商参与比较", set(result.supplier_ids) == {"S1", "S2", "S3"}),
        ("单家供应商范围", scoped.supplier_ids == ("S2",)),
        ("不同温区独立装箱", any(len(item.segments) > 1 for item in result.comparisons)),
        ("识别异常订单", costs.blocked > 0 and costs.no_plan > 0),
        ("成本覆盖度与订单数一致",
         costs.covered + costs.no_plan + costs.blocked + costs.pending_selection == costs.total),
        ("相同输入重复模拟结果一致", result_to_dict(result) == result_to_dict(repeated)),
        ("旧订单 Backup 联系信息拆分",
         backup.name == "张三" and backup.contact == "13800138000" and not backup.need_review),
    )
    return {"checks": [{"name": name, "passed": passed} for name, passed in cases]}


__all__ = ["SAMPLES", "SAMPLE_DIR", "load_samples"]
