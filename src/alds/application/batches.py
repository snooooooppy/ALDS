"""批次用例：创建、读取、预览、保存修订与放行。"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import AuditEvent, Batch, DatasetVersion, Revision
from alds.adapters.persistence.repositories import (
    add_revision,
    append_audit,
    get_order_version,
    get_revision,
    latest_revision_no,
    set_order_version,
)
from alds.application.batch_inputs import REQUIRED_KINDS, build_inputs
from alds.domain.comparison import selected_proposal, summarize_costs
from alds.domain.engine import run_batch
from alds.domain.errors import DomainError
from alds.domain.inputs import freeze_inputs, inputs_fingerprint, thaw_inputs
from alds.domain.models import (
    BatchResult,
    BoxPart,
    BoxType,
    CostSummary,
    ManualQuote,
    OrderComparison,
    PackingScheme,
    PricedSegment,
    Product,
    Proposal,
    Segment,
)
from alds.domain.packing import resolve_capacity, usable_volume
from alds.domain.pricing import RateIndex, build_rate_index
from alds.domain.rules import (
    SNAPSHOT_SCHEMA_VERSION,
    BatchParams,
    RuleConfig,
    quantize_yuan,
    to_cents,
)
from alds.domain.serialization import result_from_dict, result_to_dict

_BATCH_LOCKS: dict[int, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(batch_id: int) -> threading.Lock:
    with _LOCKS_GUARD:
        return _BATCH_LOCKS.setdefault(batch_id, threading.Lock())


def _config_json(config: RuleConfig) -> dict:
    return {
        "engine_version": config.engine_version,
        "rule_version": config.rule_version,
        "load_threshold_t": format(config.load_threshold_t, "f"),
        "max_boxes_per_order": config.max_boxes_per_order,
        "allow_combo": config.allow_combo,
        "one_order_one_supplier": config.one_order_one_supplier,
        "cross_zone_merge_forbidden": config.cross_zone_merge_forbidden,
        "amount_requires_rate": config.amount_requires_rate,
    }


@dataclass(frozen=True)
class PackingContext:
    boxes: dict[tuple[str, str], BoxType]
    products: dict[str, Product]
    schemes: tuple[PackingScheme, ...]
    allowed: dict[str, frozenset[str]]
    matrix: dict[tuple[str, str, str], int]
    alpha: Decimal
    config: RuleConfig

    def box(self, supplier_id: str, box_id: str) -> BoxType | None:
        return self.boxes.get((supplier_id, box_id))


def _rule_config(batch: Batch) -> RuleConfig:
    data = batch.rule_config or {}
    return RuleConfig(
        engine_version=batch.engine_version,
        rule_version=batch.rule_version,
        load_threshold_t=Decimal(str(data.get("load_threshold_t", "0.50"))),
        max_boxes_per_order=int(data.get("max_boxes_per_order", 5)),
        allow_combo=bool(data.get("allow_combo", True)),
        one_order_one_supplier=bool(data.get("one_order_one_supplier", True)),
        cross_zone_merge_forbidden=bool(data.get("cross_zone_merge_forbidden", True)),
        amount_requires_rate=bool(data.get("amount_requires_rate", True)),
    )


def _pricing_from_batch(batch: Batch) -> tuple[RateIndex, dict, PackingContext]:
    inputs = thaw_inputs(batch.input_snapshot)
    packing = PackingContext(
        boxes={(box.supplier_id, box.box_id): box for box in inputs.boxes},
        products={product.sap_code: product for product in inputs.products},
        schemes=inputs.packing,
        allowed={
            zone_id: frozenset(box_ids)
            for zone_id, box_ids in inputs.allowed_by_zone.items()
        },
        matrix={(s, b, sap): qty for s, b, sap, qty in inputs.capacity},
        alpha=inputs.alpha,
        config=_rule_config(batch),
    )
    return (
        build_rate_index(inputs.rates),
        {(s, g, b): band for s, g, b, band in inputs.volume_map},
        packing,
    )


def _validate_box(
    segment: Segment,
    supplier_id: str,
    box_id: str,
    n_boxes: int,
    packing: PackingContext,
) -> str:
    box = packing.box(supplier_id, box_id)
    if box is None:
        return "该供应商未提供此箱型"
    if box_id not in packing.allowed.get(segment.zone_id, frozenset()):
        return "该箱型不在温区白名单"
    usable, _verified = usable_volume(box, packing.alpha)
    sap_qty: dict[str, int] = {}
    for line in segment.lines:
        sap_qty[line.sap_code] = sap_qty.get(line.sap_code, 0) + line.qty

    if len(segment.lines) == 1:
        product = packing.products.get(segment.lines[0].sap_code)
        if product is None:
            return "缺产品主数据"
        resolved = resolve_capacity(
            supplier_id=supplier_id,
            zone_id=segment.zone_id,
            box=box,
            product=product,
            matrix=packing.matrix,
            schemes=packing.schemes,
            usable_l=usable,
        )
        if resolved is None:
            return "该箱型容量不足"
        capacity = resolved[0]
        needed = -(-segment.qty_total // capacity)
        if n_boxes < needed:
            return f"箱数不足，至少需要 {needed} 箱"
        if segment.total_volume_l > usable * n_boxes:
            return "总体积超过所选箱型的有效容积"
        return ""

    for scheme in packing.schemes:
        if (
            scheme.supplier_id != supplier_id
            or scheme.zone_id != segment.zone_id
            or scheme.box_id != box_id
            or {sap for sap, _ in scheme.contents} != set(sap_qty)
        ):
            continue
        contents = dict(scheme.contents)
        if all(
            n_boxes * contents[sap] >= qty for sap, qty in sap_qty.items()
        ) and segment.total_volume_l <= usable * n_boxes:
            return ""
    return "缺已验证混装方案，或箱数与体积不足"


@dataclass(frozen=True)
class CreatedBatch:
    batch: Batch
    revision: Revision
    result: BatchResult


@dataclass(frozen=True)
class SaveOutcome:
    revision: Revision
    result: BatchResult
    idempotent: bool = False


def create_batch(
    db: Session,
    *,
    actor: int,
    dataset_version_ids: Mapping[str, int | Sequence[int]],
    params: BatchParams,
    config: RuleConfig | None = None,
) -> CreatedBatch:
    config = config or RuleConfig()
    for kind in REQUIRED_KINDS:
        ids = dataset_version_ids.get(kind)
        if ids is None or (isinstance(ids, (list, tuple)) and not ids):
            raise DomainError("DATASET_MISSING", f"缺少数据集：{kind}")
    rows: dict[str, list[dict]] = {}
    stored_ids: dict[str, list[int]] = {}
    source_files: list[dict] = []
    for kind, ids in dataset_version_ids.items():
        id_list = [ids] if isinstance(ids, int) else list(ids)
        stored_ids[kind] = id_list
        rows[kind] = []
        for version_id in id_list:
            version = db.get(DatasetVersion, version_id)
            if version is None:
                raise DomainError("DATASET_NOT_FOUND", f"数据版本不存在：{kind}={version_id}")
            if version.kind != kind:
                raise DomainError(
                    "DATASET_KIND_MISMATCH",
                    f"数据版本类型不符：期望 {kind}，实际 {version.kind}",
                )
            rows[kind].extend(version.parsed_rows)
            source_files.append(
                {
                    "kind": kind,
                    "version_id": version.id,
                    "filename": Path(version.raw_path).name,
                    "sha256": version.content_sha256,
                }
            )
    source_files.sort(key=lambda item: (item["kind"], item["filename"]))

    inputs = build_inputs(rows, params, source_files)
    snapshot = freeze_inputs(inputs)

    batch = Batch(
        created_by=actor,
        dataset_version_ids=stored_ids,
        input_snapshot=snapshot,
        input_fingerprint=inputs_fingerprint(snapshot),
        params=params.to_json(),
        engine_version=config.engine_version,
        rule_version=config.rule_version,
        rule_config=_config_json(config),
        status="open",
    )
    db.add(batch)
    db.flush()

    result = run_batch(inputs, config)
    revision = add_revision(
        db,
        batch_id=batch.id,
        revision_no=0,
        kind="draft",
        parent_revision_no=None,
        result_snapshot=result_to_dict(result),
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        created_by=actor,
    )
    for order_id in result.order_ids:
        set_order_version(db, batch_id=batch.id, order_id=order_id, version=1, revision_no=0)
    append_audit(
        db,
        actor=actor,
        action="batch.create",
        object_type="batch",
        object_id=str(batch.id),
        after={
            "revision_no": 0,
            "orders": len(result.order_ids),
            "suppliers": list(result.supplier_ids),
        },
    )
    return CreatedBatch(batch=batch, revision=revision, result=result)


def get_batch_result(
    db: Session, batch_id: int, revision_no: int | None = None
) -> tuple[Revision, dict]:
    latest = latest_revision_no(db, batch_id)
    if latest is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    target = latest if revision_no is None else revision_no
    revision = get_revision(db, batch_id, target)
    if revision is None:
        raise DomainError("REVISION_NOT_FOUND", f"修订不存在：{target}", status=404)
    return revision, revision.result_snapshot


def batch_order_rows(db: Session, batch: Batch) -> list[dict]:
    snapshot = batch.input_snapshot or {}
    frozen = snapshot.get("orders_raw")
    if frozen:
        return [dict(row) for row in frozen]
    ids = batch.dataset_version_ids.get("orders", [])
    id_list = [ids] if isinstance(ids, int) else list(ids)
    rows: list[dict] = []
    for version_id in id_list:
        version = db.get(DatasetVersion, version_id)
        if version is not None:
            rows.extend(version.parsed_rows)
    if not rows:
        raise DomainError(
            "ORDER_SOURCE_MISSING",
            "批次缺少原始订单行",
            status=409,
        )
    return rows


def order_detail(db: Session, *, batch_id: int, order_id: str) -> list[dict]:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
    rows = [
        {**row, "line_no": line_no}
        for line_no, row in enumerate(batch_order_rows(db, batch), start=1)
        if row.get("order_id") == order_id
    ]
    if not rows:
        raise DomainError("ORDER_NOT_FOUND", "未找到该订单", status=404)
    return rows


def _find_segment(comparison: OrderComparison, spec: Mapping) -> Segment:
    unit_id = str(spec.get("unit_id") or "").strip()
    if unit_id:
        segment = next(
            (item for item in comparison.segments if item.unit_id == unit_id), None
        )
        if segment is None:
            raise DomainError(
                "UNIT_NOT_FOUND", "未找到该温区段", detail={"unit_id": unit_id}
            )
        return segment
    zone_id = str(spec.get("zone_id") or "").strip()
    hits = [item for item in comparison.segments if item.zone_id == zone_id]
    if not hits:
        raise DomainError(
            "UNIT_NOT_FOUND", "未找到该温区段", detail={"zone_id": zone_id}
        )
    if len(hits) > 1:
        raise DomainError(
            "MULTI_UNIT_IN_ZONE", "该温区存在多个发运段，请按段分别调整",
            detail={"zone_id": zone_id},
        )
    return hits[0]


def _spec_box_and_count(spec: Mapping, *, column: str = "box_id") -> tuple[str, int]:
    box_id = str(spec.get(column) or "").strip()
    if not box_id:
        raise DomainError("MANUAL_BOX_REQUIRED", "请选择箱型")
    count = spec.get("n_boxes")
    try:
        n_boxes = int(count)
    except (TypeError, ValueError, OverflowError):
        raise DomainError("N_BOXES_INVALID", "箱数必须是正整数") from None
    if n_boxes <= 0 or isinstance(count, bool) or (isinstance(count, float) and count != n_boxes):
        raise DomainError("N_BOXES_INVALID", "箱数必须是正整数")
    return box_id, n_boxes


def _rate_for(
    segment: Segment,
    supplier_id: str,
    box_id: str,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
) -> tuple[str, Decimal] | None:
    band_id = volume_map.get((supplier_id, segment.price_zone_group_id, box_id), "")
    if not band_id:
        return None
    rate = rate_index.rates.get(
        (
            supplier_id,
            segment.price_zone_group_id,
            band_id,
            segment.origin_city,
            segment.dest_city,
        )
    )
    if rate is None:
        return None
    return band_id, rate.unit_price


def _price_segment(
    segment: Segment,
    box_id: str,
    n_boxes: int,
    *,
    supplier_id: str,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
) -> PricedSegment | None:
    found = _rate_for(segment, supplier_id, box_id, rate_index, volume_map)
    if found is None:
        return None
    band_id, unit_price = found
    amount_cents = to_cents(quantize_yuan(unit_price * n_boxes))
    return PricedSegment(
        segment=segment,
        parts=(BoxPart(box_id, n_boxes, unit_price, amount_cents, band_id),),
        amount_cents=amount_cents,
        status="OK",
    )


def _apply_segments(
    comparison: OrderComparison,
    specs: Sequence[Mapping],
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
    packing: PackingContext,
) -> OrderComparison:
    covered: dict[str, tuple[Segment, str, int]] = {}
    for spec in specs:
        segment = _find_segment(comparison, spec)
        box_id, n_boxes = _spec_box_and_count(spec)
        covered[segment.unit_id] = (segment, box_id, n_boxes)

    selected = selected_proposal(comparison)
    if selected is None:
        raise DomainError("PROPOSAL_REQUIRED", "请先选择方案")
    by_unit = {item.segment.unit_id: item for item in selected.segments}
    missing = set(covered) - set(by_unit)
    if missing:
        raise DomainError(
            "UNIT_NOT_FOUND",
            "该温区段在当前方案中没有可改的箱型行",
            detail={"units": sorted(missing)},
        )

    updated: list[PricedSegment] = []
    for unit_id, item in by_unit.items():
        if unit_id not in covered:
            updated.append(item)
            continue
        segment, box_id, n_boxes = covered[unit_id]
        error = _validate_box(segment, selected.supplier_id, box_id, n_boxes, packing)
        if error:
            raise DomainError(
                "PACKING_INVALID",
                error,
                detail={"box_id": box_id, "unit_id": unit_id},
                status=422,
            )
        priced = _price_segment(
            segment,
            box_id,
            n_boxes,
            supplier_id=selected.supplier_id,
            rate_index=rate_index,
            volume_map=volume_map,
        )
        if priced is None:
            raise DomainError(
                "NO_RATE_FOR_BOX",
                "该供应商该温区该箱型没有报价，无法改箱",
                detail={"box_id": box_id, "unit_id": unit_id},
            )
        updated.append(priced)

    total = (
        sum(item.amount_cents or 0 for item in updated)
        if all(item.amount_cents is not None for item in updated)
        else None
    )
    new_selected = replace(
        selected,
        segments=tuple(updated),
        box_count=sum(part.n_boxes for item in updated for part in item.parts),
        total_cents=total,
        complete=selected.complete and total is not None,
    )
    proposals = []
    for proposal in comparison.proposals:
        if proposal.proposal_id == selected.proposal_id:
            proposals.append(new_selected)
        else:
            proposals.append(replace(proposal, is_selected=False))
    return replace(
        comparison,
        proposals=tuple(proposals),
        selected_complete=new_selected.complete,
    )


def _target_proposal(comparison: OrderComparison, manual: Mapping) -> Proposal:
    proposal_id = str(
        manual.get("proposal_id") or comparison.selected_proposal_id or ""
    ).strip()
    if proposal_id:
        found = next(
            (
                proposal
                for proposal in comparison.proposals
                if proposal.proposal_id == proposal_id
            ),
            None,
        )
        if found is None:
            raise DomainError(
                "PROPOSAL_NOT_FOUND",
                "未找到该方案",
                detail={"proposal_id": proposal_id},
            )
        return found
    supplier_id = str(
        manual.get("supplier_id") or comparison.selected_supplier_id or ""
    ).strip()
    if supplier_id:
        options = [
            proposal
            for proposal in comparison.proposals
            if proposal.supplier_id == supplier_id and proposal.complete
        ]
        if options:
            return min(
                options,
                key=lambda item: (
                    item.total_cents or 0,
                    item.box_count,
                    item.proposal_id,
                ),
            )
    raise DomainError("PROPOSAL_REQUIRED", "请先选择方案")


def _apply_manual(
    comparison: OrderComparison,
    manual: Mapping,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
    packing: PackingContext,
) -> OrderComparison:
    specs = manual.get("segments") or []
    if not specs:
        raise DomainError("MANUAL_SEGMENT_INCOMPLETE", "请至少填写一个温区段")
    target = _target_proposal(comparison, manual)
    supplier_id = target.supplier_id

    seen_zones: set[str] = set()
    priced: list[PricedSegment] = []
    entries: list[dict] = []
    first_manual_price: Decimal | None = None
    for spec in specs:
        segment = _find_segment(comparison, spec)
        if segment.zone_id in seen_zones:
            raise DomainError("MANUAL_DUPLICATE_ZONE", "同一温区只能填写一次")
        seen_zones.add(segment.zone_id)
        box_id, n_boxes = _spec_box_and_count(spec)
        error = _validate_box(segment, supplier_id, box_id, n_boxes, packing)
        if error:
            raise DomainError(
                "PACKING_INVALID",
                error,
                detail={"box_id": box_id, "unit_id": segment.unit_id},
                status=422,
            )
        price_text = str(spec.get("unit_price") or "").strip()
        if price_text:
            try:
                unit_price = Decimal(price_text)
            except InvalidOperation:
                raise DomainError("MANUAL_UNIT_PRICE_INVALID", "单价必须是正数") from None
            if not unit_price.is_finite() or unit_price <= 0:
                raise DomainError("MANUAL_UNIT_PRICE_INVALID", "单价必须是正数")
            band_id = ""
            source = "人工填写单价"
            if first_manual_price is None:
                first_manual_price = unit_price
        else:
            found = _rate_for(segment, supplier_id, box_id, rate_index, volume_map)
            if found is None:
                raise DomainError(
                    "NO_RATE_FOR_BOX",
                    "该供应商该温区该箱型没有报价，请填写单价或改选供应商",
                    detail={"box_id": box_id},
                )
            band_id, unit_price = found
            source = "人工指定"
        amount_cents = to_cents(quantize_yuan(unit_price * n_boxes))
        priced.append(
            PricedSegment(
                segment=segment,
                parts=(BoxPart(box_id, n_boxes, unit_price, amount_cents, band_id),),
                amount_cents=amount_cents,
                status="OK",
            )
        )
        entries.append(
            {
                "zone_id": segment.zone_id,
                "zone_label": segment.zone_label,
                "box_id": box_id,
                "n_boxes": n_boxes,
                "unit_price": format(unit_price, "f"),
                "amount_cents": amount_cents,
                "source": source,
            }
        )

    total_cents = sum(item.amount_cents or 0 for item in priced)
    source = "人工填写单价" if first_manual_price is not None else "人工指定"
    manual_quote = ManualQuote(
        released=True,
        source=source,
        total_cents=total_cents,
        unit_price=first_manual_price,
        segments=tuple(entries),
    )
    new_target = replace(
        target,
        segments=tuple(priced),
        box_count=sum(part.n_boxes for item in priced for part in item.parts),
        total_cents=total_cents,
        manual_quote=manual_quote,
        is_selected=True,
    )
    proposals = []
    for proposal in comparison.proposals:
        if proposal.proposal_id == target.proposal_id:
            proposals.append(new_target)
        else:
            proposals.append(replace(proposal, is_selected=False))
    return replace(
        comparison,
        proposals=tuple(proposals),
        selected_proposal_id=target.proposal_id,
        selected_supplier_id=supplier_id,
        selected_complete=target.complete,
        selection_pending=False,
    )


def _select_proposal(
    comparison: OrderComparison, proposal: Proposal
) -> OrderComparison:
    if not proposal.complete and not (
        proposal.manual_quote and proposal.manual_quote.released
    ):
        raise DomainError("PROPOSAL_INCOMPLETE", "该方案不完整，不能选用", status=422)
    proposals = tuple(
        replace(item, is_selected=item.proposal_id == proposal.proposal_id)
        for item in comparison.proposals
    )
    return replace(
        comparison,
        proposals=proposals,
        selected_proposal_id=proposal.proposal_id,
        selected_supplier_id=proposal.supplier_id,
        selected_complete=proposal.complete,
        selection_pending=False,
    )


def apply_change(
    result: BatchResult,
    order_id: str,
    changes: Mapping,
    *,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
    packing: PackingContext,
) -> BatchResult:
    comparison = next(
        (item for item in result.comparisons if item.order_id == order_id), None
    )
    if comparison is None:
        raise DomainError("ORDER_NOT_FOUND", "未找到该订单", detail={"order_id": order_id})

    if "selected_proposal_id" in changes:
        proposal_id = str(changes["selected_proposal_id"] or "").strip()
        proposal = next(
            (
                item
                for item in comparison.proposals
                if item.proposal_id == proposal_id
            ),
            None,
        )
        if proposal is None:
            raise DomainError(
                "PROPOSAL_NOT_FOUND",
                "未找到该方案",
                detail={"order_id": order_id, "proposal_id": proposal_id},
            )
        updated = _select_proposal(comparison, proposal)
    elif "selected_supplier" in changes:
        supplier_id = str(changes["selected_supplier"] or "").strip()
        options = [
            item
            for item in comparison.proposals
            if item.supplier_id == supplier_id and item.complete
        ]
        if not options:
            raise DomainError(
                "PROPOSAL_NOT_FOUND",
                "该供应商没有可用方案",
                detail={"order_id": order_id, "supplier_id": supplier_id},
            )
        proposal = min(
            options,
            key=lambda item: (item.total_cents or 0, item.box_count, item.proposal_id),
        )
        updated = _select_proposal(comparison, proposal)
    elif "segments" in changes:
        updated = _apply_segments(
            comparison, changes["segments"] or [], rate_index, volume_map, packing
        )
    elif "manual" in changes:
        updated = _apply_manual(
            comparison, changes["manual"] or {}, rate_index, volume_map, packing
        )
    else:
        raise DomainError(
            "UNSUPPORTED_CHANGE",
            "该修改类型尚未接入",
            detail={"changes": sorted(changes)},
            status=422,
        )

    comparisons = tuple(
        updated if item.order_id == order_id else item for item in result.comparisons
    )
    by_order = {item.order_id: item for item in comparisons}
    return replace(
        result,
        comparisons=comparisons,
        cost_summary=summarize_costs(by_order, result.order_ids),
    )


def preview_change(
    db: Session, *, batch_id: int, order_id: str, changes: Mapping
) -> BatchResult:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
    rate_index, volume_map, packing = _pricing_from_batch(batch)
    _revision, snapshot = get_batch_result(db, batch_id)
    return apply_change(
        result_from_dict(snapshot), order_id, changes,
        rate_index=rate_index, volume_map=volume_map, packing=packing,
    )


def save_change(
    db: Session,
    *,
    actor: int,
    batch_id: int,
    order_id: str,
    changes: Mapping,
    expected_order_version: int,
    mutation_id: str | None = None,
    reason: str | None = None,
) -> SaveOutcome:
    if "manual" in changes and not (reason or "").strip():
        raise DomainError("REASON_REQUIRED", "人工补价或放行必须填写原因")

    with _lock_for(batch_id):
        if mutation_id:
            existing = db.scalar(
                select(Revision).where(
                    Revision.batch_id == batch_id, Revision.mutation_id == mutation_id
                )
            )
            if existing is not None:
                return SaveOutcome(
                    revision=existing,
                    result=result_from_dict(existing.result_snapshot),
                    idempotent=True,
                )

        batch = db.get(Batch, batch_id)
        if batch is None:
            raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
        latest = latest_revision_no(db, batch_id)
        if latest is None:
            raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
        base = get_revision(db, batch_id, latest)
        if base is None:
            raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)

        current = get_order_version(db, batch_id, order_id)
        if current is None:
            raise DomainError("ORDER_NOT_FOUND", "未找到该订单", detail={"order_id": order_id})
        if current.version != expected_order_version:
            raise DomainError(
                "ORDER_VERSION_CONFLICT",
                "该订单已被他人修改，请刷新后重试",
                detail={
                    "expected": expected_order_version,
                    "actual": current.version,
                    "latest_revision": latest,
                },
                status=409,
            )

        rate_index, volume_map, packing = _pricing_from_batch(batch)
        before = result_from_dict(base.result_snapshot)
        result = apply_change(
            before, order_id, changes,
            rate_index=rate_index, volume_map=volume_map, packing=packing,
        )
        revision_no = latest + 1
        revision = add_revision(
            db,
            batch_id=batch_id,
            revision_no=revision_no,
            kind="draft",
            parent_revision_no=latest,
            result_snapshot=result_to_dict(result),
            schema_version=SNAPSHOT_SCHEMA_VERSION,
            created_by=actor,
            reason=reason,
            mutation_id=mutation_id,
        )
        set_order_version(
            db,
            batch_id=batch_id,
            order_id=order_id,
            version=current.version + 1,
            revision_no=revision_no,
        )
        append_audit(
            db,
            actor=actor,
            action="order.update",
            object_type="order",
            object_id=order_id,
            before=_order_audit(before, order_id),
            after=_order_audit(result, order_id),
            reason=reason,
            request_id=mutation_id,
        )
        return SaveOutcome(revision=revision, result=result)


@dataclass(frozen=True)
class BulkOutcome:
    results: list[dict]
    changed: list[OrderComparison]
    cost_summary: CostSummary
    revision_no: int | None
    idempotent: bool = False


def _apply_items(
    db: Session,
    batch_id: int,
    base: BatchResult,
    items: Sequence[Mapping],
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
    packing: PackingContext,
) -> tuple[BatchResult, list[dict], list[OrderComparison], dict[str, int]]:
    results: list[dict] = []
    applied_ids: list[str] = []
    versions: dict[str, int] = {}
    seen: set[str] = set()

    for item in items:
        order_id = str(item.get("order_id") or "").strip()
        if not order_id or order_id in seen:
            results.append(
                {
                    "order_id": order_id,
                    "status": "rejected",
                    "code": "DUPLICATE_ORDER",
                    "message": "订单为空或重复",
                }
            )
            continue
        seen.add(order_id)
        try:
            expected = int(item.get("expected_order_version") or 0)
        except (TypeError, ValueError):
            expected = 0
        changes = item.get("changes") or {}

        current = get_order_version(db, batch_id, order_id)
        if current is None:
            results.append(
                {
                    "order_id": order_id,
                    "status": "conflict",
                    "code": "ORDER_NOT_FOUND",
                    "message": "未找到该订单",
                }
            )
            continue
        if current.version != expected:
            results.append(
                {
                    "order_id": order_id,
                    "status": "conflict",
                    "code": "ORDER_VERSION_CONFLICT",
                    "message": "该订单已被修改，请刷新后重试",
                    "actual": current.version,
                }
            )
            continue

        try:
            base = apply_change(
                base,
                order_id,
                changes,
                rate_index=rate_index,
                volume_map=volume_map,
                packing=packing,
            )
        except DomainError as exc:
            results.append(
                {
                    "order_id": order_id,
                    "status": "rejected",
                    "code": exc.code,
                    "message": exc.message,
                    "detail": exc.detail,
                }
            )
            continue

        versions[order_id] = current.version + 1
        applied_ids.append(order_id)
        results.append(
            {
                "order_id": order_id,
                "status": "applied",
                "order_version": current.version + 1,
            }
        )

    applied = set(applied_ids)
    changed = [item for item in base.comparisons if item.order_id in applied]
    return base, results, changed, versions


def preview_changes(
    db: Session, *, batch_id: int, items: Sequence[Mapping]
) -> BulkOutcome:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
    latest = latest_revision_no(db, batch_id)
    if latest is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    base = get_revision(db, batch_id, latest)
    if base is None:
        raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)
    rate_index, volume_map, packing = _pricing_from_batch(batch)
    final, results, changed, _versions = _apply_items(
        db, batch_id, result_from_dict(base.result_snapshot), items,
        rate_index, volume_map, packing,
    )
    return BulkOutcome(
        results=results,
        changed=changed,
        cost_summary=final.cost_summary,
        revision_no=latest,
    )


def commit_changes(
    db: Session,
    *,
    actor: int,
    batch_id: int,
    items: Sequence[Mapping],
    mutation_id: str,
    reason: str | None = None,
) -> BulkOutcome:
    mutation_id = (mutation_id or "").strip()
    if not mutation_id:
        raise DomainError("MUTATION_ID_REQUIRED", "批量保存必须提供幂等键")
    if any("manual" in (item.get("changes") or {}) for item in items) and not (
        reason or ""
    ).strip():
        raise DomainError("REASON_REQUIRED", "人工补价或放行必须填写原因")

    with _lock_for(batch_id):
        existing = db.scalar(
            select(Revision).where(
                Revision.batch_id == batch_id, Revision.mutation_id == mutation_id
            )
        )
        if existing is not None:
            event = db.scalar(
                select(AuditEvent)
                .where(
                    AuditEvent.request_id == mutation_id,
                    AuditEvent.action == "batch.bulk_update",
                )
                .limit(1)
            )
            results = (event.after or {}).get("results", []) if event is not None else []
            applied = {
                item["order_id"]
                for item in results
                if item.get("status") == "applied"
            }
            result = result_from_dict(existing.result_snapshot)
            return BulkOutcome(
                results=results,
                changed=[item for item in result.comparisons if item.order_id in applied],
                cost_summary=result.cost_summary,
                revision_no=existing.revision_no,
                idempotent=True,
            )

        batch = db.get(Batch, batch_id)
        if batch is None:
            raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
        latest = latest_revision_no(db, batch_id)
        if latest is None:
            raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
        base = get_revision(db, batch_id, latest)
        if base is None:
            raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)

        rate_index, volume_map, packing = _pricing_from_batch(batch)
        final, results, changed, versions = _apply_items(
            db, batch_id, result_from_dict(base.result_snapshot), items,
            rate_index, volume_map, packing,
        )
        if not changed:
            return BulkOutcome(
                results=results,
                changed=[],
                cost_summary=final.cost_summary,
                revision_no=latest,
            )

        revision_no = latest + 1
        add_revision(
            db,
            batch_id=batch_id,
            revision_no=revision_no,
            kind="draft",
            parent_revision_no=latest,
            result_snapshot=result_to_dict(final),
            schema_version=SNAPSHOT_SCHEMA_VERSION,
            created_by=actor,
            reason=reason,
            mutation_id=mutation_id,
        )
        for order_id, version in versions.items():
            set_order_version(
                db,
                batch_id=batch_id,
                order_id=order_id,
                version=version,
                revision_no=revision_no,
            )
        append_audit(
            db,
            actor=actor,
            action="batch.bulk_update",
            object_type="batch",
            object_id=str(batch_id),
            after={"revision_no": revision_no, "results": results},
            reason=reason,
            request_id=mutation_id,
        )
        return BulkOutcome(
            results=results,
            changed=changed,
            cost_summary=final.cost_summary,
            revision_no=revision_no,
        )


def order_options(db: Session, *, batch_id: int, order_id: str) -> dict:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
    latest = latest_revision_no(db, batch_id)
    if latest is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    revision = get_revision(db, batch_id, latest)
    if revision is None:
        raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)
    result = result_from_dict(revision.result_snapshot)
    comparison = next(
        (item for item in result.comparisons if item.order_id == order_id), None
    )
    if comparison is None:
        raise DomainError("ORDER_NOT_FOUND", "未找到该订单", status=404)

    rate_index, volume_map, packing = _pricing_from_batch(batch)
    suppliers = [
        {
            "supplier_id": proposal.supplier_id,
            "proposal_id": proposal.proposal_id,
            "objective": proposal.objective,
            "complete": proposal.complete,
            "total_cents": proposal.total_cents,
        }
        for proposal in comparison.proposals
    ]
    zones = [
        {
            "zone_id": segment.zone_id,
            "zone_label": segment.zone_label,
            "unit_id": segment.unit_id,
        }
        for segment in comparison.segments
    ]
    supplier_ids = sorted({proposal.supplier_id for proposal in comparison.proposals})
    boxes: dict[str, dict[str, list[dict]]] = {}
    for supplier_id in supplier_ids:
        boxes[supplier_id] = {}
        for segment in comparison.segments:
            options = []
            for (box_supplier, box_id), box in packing.boxes.items():
                if box_supplier != supplier_id:
                    continue
                if box_id not in packing.allowed.get(segment.zone_id, frozenset()):
                    continue
                band_id = volume_map.get(
                    (supplier_id, segment.price_zone_group_id, box_id), ""
                )
                has_rate = bool(
                    band_id
                    and rate_index.rates.get(
                        (
                            supplier_id,
                            segment.price_zone_group_id,
                            band_id,
                            segment.origin_city,
                            segment.dest_city,
                        )
                    )
                )
                options.append(
                    {
                        "box_id": box.box_id,
                        "box_name": box.box_name,
                        "has_rate": has_rate,
                    }
                )
            options.sort(key=lambda item: item["box_id"])
            boxes[supplier_id][segment.zone_id] = options

    return {
        "order_id": order_id,
        "suppliers": suppliers,
        "zones": zones,
        "boxes": boxes,
        "missing_fields": [],
    }


def batch_release_problems(result: BatchResult) -> list[dict]:
    problems = []
    for comparison in result.comparisons:
        reasons = list(comparison.review_reasons)
        if not comparison.bookable:
            problems.append(
                {"order_id": comparison.order_id, "reasons": reasons or ["存在红级异常或阻断"]}
            )
            continue
        if comparison.selection_pending:
            problems.append(
                {"order_id": comparison.order_id, "reasons": ["存在待选择方案"]}
            )
            continue
        selected = selected_proposal(comparison)
        if selected is None:
            problems.append(
                {"order_id": comparison.order_id, "reasons": ["未选择方案"]}
            )
        elif not selected.complete and not (
            selected.manual_quote and selected.manual_quote.released
        ):
            problems.append(
                {"order_id": comparison.order_id, "reasons": ["选中方案不完整"]}
            )
        elif selected.total_cents is None and not (
            selected.manual_quote and selected.manual_quote.released
        ):
            problems.append(
                {"order_id": comparison.order_id, "reasons": ["选中方案没有金额"]}
            )
    return problems


def release_batch(
    db: Session,
    *,
    actor: int,
    batch_id: int,
    reason: str,
    revision_no: int | None = None,
    expected_revision_no: int | None = None,
) -> Revision:
    reason = (reason or "").strip()
    if not reason:
        raise DomainError("REASON_REQUIRED", "放行必须填写原因")
    latest = latest_revision_no(db, batch_id)
    if latest is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    if expected_revision_no is not None and expected_revision_no != latest:
        raise DomainError(
            "REVISION_CONFLICT",
            "批次已有新修订，请刷新后重新放行",
            detail={"expected": expected_revision_no, "actual": latest},
            status=409,
        )
    latest_revision = get_revision(db, batch_id, latest)
    if latest_revision is None:
        raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)
    if revision_no is None and latest_revision.kind == "released":
        return latest_revision

    target = latest if revision_no is None else revision_no
    base = get_revision(db, batch_id, target)
    if base is None:
        raise DomainError("REVISION_NOT_FOUND", f"修订不存在：{target}", status=404)

    if base.schema_version < SNAPSHOT_SCHEMA_VERSION:
        raise DomainError(
            "BATCH_SNAPSHOT_OUTDATED",
            "该批次由旧版本创建，请用原数据新建批次后重新校验与放行",
            detail={"schema_version": base.schema_version},
            status=409,
        )

    result = result_from_dict(base.result_snapshot)
    problems = batch_release_problems(result)
    if problems:
        raise DomainError(
            "BATCH_NOT_BOOKABLE",
            "存在不满足预约条件的订单，整批不能放行",
            detail={"orders": problems},
            status=409,
        )
    new_no = latest + 1
    revision = add_revision(
        db,
        batch_id=batch_id,
        revision_no=new_no,
        kind="released",
        parent_revision_no=target,
        result_snapshot=base.result_snapshot,
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        created_by=actor,
        reason=reason,
    )
    append_audit(
        db,
        actor=actor,
        action="batch.release",
        object_type="batch",
        object_id=str(batch_id),
        before={"revision_no": target},
        after={"revision_no": new_no},
        reason=reason,
    )
    return revision


def _order_audit(result: BatchResult, order_id: str) -> dict:
    comparison = next(
        (item for item in result.comparisons if item.order_id == order_id),
        None,
    )
    if comparison is None:
        return {}
    selected = selected_proposal(comparison)
    return {
        "selected_proposal_id": comparison.selected_proposal_id,
        "selected_supplier": comparison.selected_supplier_id,
        "selected_complete": comparison.selected_complete,
        "total_cents": selected.total_cents if selected else None,
        "released": bool(selected and selected.manual_quote and selected.manual_quote.released),
    }


__all__ = [
    "BulkOutcome",
    "CreatedBatch",
    "SaveOutcome",
    "apply_change",
    "commit_changes",
    "create_batch",
    "get_batch_result",
    "order_options",
    "preview_changes",
    "preview_change",
    "release_batch",
    "save_change",
]
