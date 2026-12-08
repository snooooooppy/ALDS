"""批次用例：创建、读取、预览、保存修订与放行。"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import Batch, DatasetVersion, Revision
from alds.adapters.persistence.repositories import (
    add_revision,
    append_audit,
    get_order_version,
    get_revision,
    latest_revision_no,
    set_order_version,
)
from alds.application.batch_inputs import build_inputs
from alds.domain.comparison import summarize_costs
from alds.domain.engine import run_batch
from alds.domain.errors import DomainError
from alds.domain.inputs import freeze_inputs, inputs_fingerprint, thaw_inputs
from alds.domain.models import (
    BatchResult,
    BoxPart,
    ManualQuote,
    OrderComparison,
    PricedSegment,
    Segment,
)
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


def _pricing_from_batch(batch: Batch) -> tuple[RateIndex, dict]:
    inputs = thaw_inputs(batch.input_snapshot)
    return (
        build_rate_index(inputs.rates),
        {(s, g, b): band for s, g, b, band in inputs.volume_map},
    )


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
    try:
        n_boxes = int(spec.get("n_boxes"))
    except (TypeError, ValueError):
        raise DomainError("N_BOXES_INVALID", "箱数必须是正整数") from None
    if n_boxes <= 0:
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
) -> OrderComparison:
    covered: dict[str, tuple[Segment, str, int]] = {}
    for spec in specs:
        segment = _find_segment(comparison, spec)
        box_id, n_boxes = _spec_box_and_count(spec)
        covered[segment.unit_id] = (segment, box_id, n_boxes)

    selected_id = comparison.selected_supplier_id
    if selected_id is None:
        raise DomainError("PROPOSAL_NOT_FOUND", "请先选择供应商")
    selected = next(
        (item for item in comparison.proposals if item.supplier_id == selected_id), None
    )
    if selected is None:
        raise DomainError("PROPOSAL_NOT_FOUND", "选中的供应商没有方案")
    missing_units = set(covered) - {
        item.segment.unit_id for item in selected.segments
    }
    if missing_units:
        raise DomainError(
            "UNIT_NOT_FOUND",
            "该温区段在当前方案中没有可改的箱型行",
            detail={"units": sorted(missing_units)},
        )

    proposals = []
    for proposal in comparison.proposals:
        by_unit = {item.segment.unit_id: item for item in proposal.segments}
        updated: list[PricedSegment] = []
        ok = True
        for unit_id, item in by_unit.items():
            if unit_id not in covered:
                updated.append(item)
                continue
            segment, box_id, n_boxes = covered[unit_id]
            priced = _price_segment(
                segment,
                box_id,
                n_boxes,
                supplier_id=proposal.supplier_id,
                rate_index=rate_index,
                volume_map=volume_map,
            )
            if priced is None:
                ok = False
                if proposal.supplier_id == selected_id:
                    raise DomainError(
                        "NO_RATE_FOR_BOX",
                        "该供应商该温区该箱型没有报价，无法改箱",
                        detail={"box_id": box_id, "unit_id": unit_id},
                    )
                updated.append(replace(item, amount_cents=None, status="NO_RATE_FOR_BOX"))
                continue
            updated.append(priced)
        if set(covered) - set(by_unit):
            ok = False
        total = (
            sum(item.amount_cents or 0 for item in updated)
            if ok and all(item.amount_cents is not None for item in updated)
            else None
        )
        proposals.append(replace(proposal, segments=tuple(updated), total_cents=total))

    updated_selected = next(
        item for item in proposals if item.supplier_id == selected_id
    )
    return replace(
        comparison,
        proposals=tuple(proposals),
        selected_complete=updated_selected.complete,
    )


def _apply_manual(
    comparison: OrderComparison,
    manual: Mapping,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
) -> OrderComparison:
    specs = manual.get("segments") or []
    if not specs:
        raise DomainError("MANUAL_SEGMENT_INCOMPLETE", "请至少填写一个温区段")
    supplier_id = str(manual.get("supplier_id") or comparison.selected_supplier_id or "")
    supplier_id = supplier_id.strip()
    if not supplier_id:
        raise DomainError("PROPOSAL_NOT_FOUND", "请先选择供应商")
    selected = next(
        (item for item in comparison.proposals if item.supplier_id == supplier_id), None
    )
    if selected is None:
        raise DomainError("PROPOSAL_NOT_FOUND", "该供应商没有可用方案")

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
        price_text = str(spec.get("unit_price") or "").strip()
        if price_text:
            try:
                unit_price = Decimal(price_text)
            except InvalidOperation:
                raise DomainError("MANUAL_UNIT_PRICE_INVALID", "单价必须是正数") from None
            if unit_price <= 0:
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
    proposals = tuple(
        replace(
            proposal,
            segments=tuple(priced),
            total_cents=total_cents,
            manual_quote=manual_quote,
            is_selected=proposal.supplier_id == supplier_id,
            is_recommended=proposal.is_recommended,
        )
        if proposal.supplier_id == supplier_id
        else replace(proposal, is_selected=False)
        for proposal in comparison.proposals
    )
    return replace(
        comparison,
        proposals=proposals,
        selected_supplier_id=supplier_id,
        selected_complete=selected.complete,
    )


def apply_change(
    result: BatchResult,
    order_id: str,
    changes: Mapping,
    *,
    rate_index: RateIndex,
    volume_map: Mapping[tuple[str, str, str], str],
) -> BatchResult:
    comparison = next(
        (item for item in result.comparisons if item.order_id == order_id), None
    )
    if comparison is None:
        raise DomainError("ORDER_NOT_FOUND", "未找到该订单", detail={"order_id": order_id})

    if "selected_supplier" in changes:
        supplier_id = str(changes["selected_supplier"] or "").strip()
        proposal = next(
            (item for item in comparison.proposals if item.supplier_id == supplier_id), None
        )
        if proposal is None:
            raise DomainError(
                "PROPOSAL_NOT_FOUND",
                "该供应商没有可用方案",
                detail={"order_id": order_id, "supplier_id": supplier_id},
            )
        updated = replace(
            comparison,
            proposals=tuple(
                replace(item, is_selected=item.supplier_id == supplier_id)
                for item in comparison.proposals
            ),
            selected_supplier_id=supplier_id,
            selected_complete=proposal.complete,
        )
    elif "segments" in changes:
        updated = _apply_segments(comparison, changes["segments"] or [], rate_index, volume_map)
    elif "manual" in changes:
        updated = _apply_manual(comparison, changes["manual"] or {}, rate_index, volume_map)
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
    rate_index, volume_map = _pricing_from_batch(batch)
    _revision, snapshot = get_batch_result(db, batch_id)
    return apply_change(
        result_from_dict(snapshot), order_id, changes,
        rate_index=rate_index, volume_map=volume_map,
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

        rate_index, volume_map = _pricing_from_batch(batch)
        before = result_from_dict(base.result_snapshot)
        result = apply_change(
            before, order_id, changes,
            rate_index=rate_index, volume_map=volume_map,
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


def release_batch(
    db: Session,
    *,
    actor: int,
    batch_id: int,
    reason: str,
    revision_no: int | None = None,
) -> Revision:
    reason = (reason or "").strip()
    if not reason:
        raise DomainError("REASON_REQUIRED", "放行必须填写原因")
    latest = latest_revision_no(db, batch_id)
    if latest is None:
        raise DomainError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    latest_revision = get_revision(db, batch_id, latest)
    if latest_revision is None:
        raise DomainError("REVISION_NOT_FOUND", "批次修订丢失", status=404)
    if revision_no is None and latest_revision.kind == "released":
        return latest_revision

    target = latest if revision_no is None else revision_no
    base = get_revision(db, batch_id, target)
    if base is None:
        raise DomainError("REVISION_NOT_FOUND", f"修订不存在：{target}", status=404)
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
    selected = next(
        (
            item
            for item in comparison.proposals
            if item.supplier_id == comparison.selected_supplier_id
        ),
        None,
    )
    return {
        "selected_supplier": comparison.selected_supplier_id,
        "selected_complete": comparison.selected_complete,
        "total_cents": selected.total_cents if selected else None,
        "released": bool(selected and selected.manual_quote and selected.manual_quote.released),
    }


__all__ = [
    "CreatedBatch",
    "SaveOutcome",
    "apply_change",
    "create_batch",
    "get_batch_result",
    "preview_change",
    "release_batch",
    "save_change",
]
