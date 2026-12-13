import csv
import io
from decimal import Decimal
from pathlib import Path

import pytest

from alds.adapters.persistence.repositories import get_order_version
from alds.adapters.spreadsheets.schemas import ORDER_FIELDS
from alds.application.accounts import create_account
from alds.application.batches import (
    create_batch,
    get_batch_result,
    preview_change,
    release_batch,
    save_change,
)
from alds.application.datasets import import_dataset
from alds.domain.errors import DomainError
from alds.domain.inputs import freeze_inputs, thaw_inputs
from alds.domain.rules import BatchParams

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ORDER_ID = "P001|01|SAPC1"


def _order_values(qty: int = 10, **overrides: str) -> dict:
    values = {
        "plan_id": "P001",
        "center_id": "01",
        "center_sap": "SAPC1",
        "sap_code": "CN05-IBI363010",
        "drug_name": "注射用重组蛋白A",
        "zone_raw": "2-8℃",
        "qty": str(qty),
        "hospital_city": "北京",
        "hospital_address": "北京市朝阳区示例路 1 号",
        "arrival_time": "2026-12-10 10:00",
    }
    values.update(overrides)
    return values


def _order_rows(rows: list[dict]) -> bytes:
    header = [field.cn for field in ORDER_FIELDS]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for values in rows:
        writer.writerow([values.get(field.key, "") for field in ORDER_FIELDS])
    return buffer.getvalue().encode("utf-8-sig")


def _order_csv(qty: int = 10) -> bytes:
    return _order_rows([_order_values(qty)])


def _quotes_bytes(name: str, price: str | None = None) -> bytes:
    path = FIXTURES / f"data/quotes_v2/{name}"
    if price is None:
        return path.read_bytes()
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    header = rows[0]
    band_index = header.index("volume_band_id")
    dest_index = header.index("dest_city")
    price_index = header.index("unit_price")
    for row in rows[1:]:
        if row[band_index] == "V2" and row[dest_index] == "北京":
            row[price_index] = price
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def _import(db, account_id: int, tmp_path, *, kind: str, filename: str, content: bytes) -> int:
    return import_dataset(
        db,
        kind=kind,
        filename=filename,
        content=content,
        uploaded_by=account_id,
        raw_dir=tmp_path,
    ).version.id


def _datasets(
    db,
    account_id: int,
    tmp_path,
    *,
    s1_price: str | None = None,
    orders_content: bytes | None = None,
) -> dict:
    data = FIXTURES / "data"
    return {
        "quotes": [
            _import(
                db,
                account_id,
                tmp_path,
                kind="quotes",
                filename="S1.csv",
                content=_quotes_bytes("分配报价_S1_生生物流.csv", s1_price),
            ),
            _import(
                db,
                account_id,
                tmp_path,
                kind="quotes",
                filename="S2.csv",
                content=_quotes_bytes("分配报价_S2_中集冷云.csv"),
            ),
        ],
        "geo": _import(
            db, account_id, tmp_path, kind="geo",
            filename="geo.csv", content=(data / "箱型几何规格.csv").read_bytes(),
        ),
        "pv": _import(
            db, account_id, tmp_path, kind="pv",
            filename="pv.csv", content=(data / "产品体积主数据.csv").read_bytes(),
        ),
        "cap": _import(
            db, account_id, tmp_path, kind="cap",
            filename="cap.csv", content=(data / "分配模拟容量矩阵.csv").read_bytes(),
        ),
        "orders": _import(
            db, account_id, tmp_path, kind="orders",
            filename="orders.csv", content=orders_content or _order_csv(),
        ),
        "region": _import(
            db, account_id, tmp_path, kind="region",
            filename="region.csv", content=(data / "区域字典.csv").read_bytes(),
        ),
        "zones": _import(
            db, account_id, tmp_path, kind="zones",
            filename="zones.csv", content=(data / "业务温区字典.csv").read_bytes(),
        ),
        "allowed_boxes": _import(
            db, account_id, tmp_path, kind="allowed_boxes",
            filename="allowed.csv", content=(data / "温区允许箱型.csv").read_bytes(),
        ),
        "volume_map": _import(
            db, account_id, tmp_path, kind="volume_map",
            filename="volume_map.csv", content=(data / "分配模拟体积档映射.csv").read_bytes(),
        ),
    }


def _params() -> BatchParams:
    return BatchParams(alpha=Decimal("0.80"), origin_city="苏州")


def _create(db, account_id: int, datasets: dict):
    return create_batch(
        db, actor=account_id, dataset_version_ids=datasets, params=_params()
    )


def test_create_batch_freezes_inputs_and_writes_revision_zero(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))

    assert created.revision.revision_no == 0
    assert created.revision.kind == "draft"
    assert created.result.order_ids == (ORDER_ID,)
    comparison = created.result.comparisons[0]
    assert {proposal.supplier_id for proposal in comparison.proposals} == {"S1", "S2"}
    assert comparison.selected_supplier_id in {"S1", "S2"}
    assert comparison.selected_complete
    assert created.result.cost_summary.covered == 1

    snapshot = created.batch.input_snapshot
    assert snapshot["alpha"] == "0.80"
    assert snapshot["origin_city"] == "苏州"
    assert len(snapshot["rates"]) > 0
    assert created.batch.input_fingerprint

    order_version = get_order_version(db_session, created.batch.id, ORDER_ID)
    assert order_version is not None and order_version.version == 1


def test_save_switch_supplier_creates_revision_and_bumps_version(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    comparison = created.result.comparisons[0]
    other = next(
        proposal.supplier_id
        for proposal in comparison.proposals
        if proposal.supplier_id != comparison.selected_supplier_id
    )

    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"selected_supplier": other},
        expected_order_version=1,
        mutation_id="m1",
    )
    assert outcome.revision.revision_no == 1
    assert outcome.revision.parent_revision_no == 0
    assert outcome.result.comparisons[0].selected_supplier_id == other

    order_version = get_order_version(db_session, created.batch.id, ORDER_ID)
    assert order_version is not None and order_version.version == 2

    _rev0, snapshot0 = get_batch_result(db_session, created.batch.id, 0)
    assert snapshot0["comparisons"][0]["selected_supplier_id"] == comparison.selected_supplier_id


def test_save_is_idempotent_and_rejects_stale_version(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    comparison = created.result.comparisons[0]
    other = next(
        proposal.supplier_id
        for proposal in comparison.proposals
        if proposal.supplier_id != comparison.selected_supplier_id
    )

    first = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"selected_supplier": other},
        expected_order_version=1,
        mutation_id="same",
    )
    again = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"selected_supplier": other},
        expected_order_version=1,
        mutation_id="same",
    )
    assert again.idempotent
    assert again.revision.revision_no == first.revision.revision_no

    with pytest.raises(DomainError) as exc:
        save_change(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            order_id=ORDER_ID,
            changes={"selected_supplier": other},
            expected_order_version=1,
            mutation_id="stale",
        )
    assert exc.value.code == "ORDER_VERSION_CONFLICT"


def test_quote_change_does_not_affect_existing_batch(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    datasets = _datasets(db_session, account.id, tmp_path)
    created = _create(db_session, account.id, datasets)

    old_s1 = next(
        proposal for proposal in created.result.comparisons[0].proposals
        if proposal.supplier_id == "S1"
    )
    old_total = old_s1.total_cents

    cheap = _datasets(db_session, account.id, tmp_path, s1_price="999.00")
    new_batch = _create(db_session, account.id, cheap)
    new_s1 = next(
        proposal for proposal in new_batch.result.comparisons[0].proposals
        if proposal.supplier_id == "S1"
    )
    assert new_s1.total_cents != old_total

    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"selected_supplier": "S1"},
        expected_order_version=1,
        mutation_id="after-quote-change",
    )
    switched_s1 = next(
        proposal for proposal in outcome.result.comparisons[0].proposals
        if proposal.supplier_id == "S1"
    )
    assert switched_s1.total_cents == old_total

    _rev, snapshot = get_batch_result(db_session, created.batch.id, 0)
    stored_s1 = next(
        proposal for proposal in snapshot["comparisons"][0]["proposals"]
        if proposal["supplier_id"] == "S1"
    )
    assert stored_s1["total_cents"] == old_total


def test_preview_does_not_write(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    other = next(
        proposal.supplier_id
        for proposal in created.result.comparisons[0].proposals
        if proposal.supplier_id != created.result.comparisons[0].selected_supplier_id
    )
    preview = preview_change(
        db_session,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"selected_supplier": other},
    )
    assert preview.comparisons[0].selected_supplier_id == other
    latest = get_batch_result(db_session, created.batch.id)[0]
    assert latest.revision_no == 0


def test_unknown_change_rejected(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    with pytest.raises(DomainError) as exc:
        preview_change(
            db_session,
            batch_id=created.batch.id,
            order_id=ORDER_ID,
            changes={"unknown_action": True},
        )
    assert exc.value.code == "UNSUPPORTED_CHANGE"


def test_freeze_thaw_roundtrip(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    snapshot = created.batch.input_snapshot
    assert freeze_inputs(thaw_inputs(snapshot)) == snapshot


def _selected(created):
    comparison = created.result.comparisons[0]
    proposal = next(
        item
        for item in comparison.proposals
        if item.supplier_id == comparison.selected_supplier_id
    )
    return comparison, proposal


def test_save_segment_change_reprices_selected_order(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    _comparison, proposal = _selected(created)
    old_total = proposal.total_cents
    unit_id = proposal.segments[0].segment.unit_id

    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={"segments": [{"unit_id": unit_id, "box_id": "BX56", "n_boxes": 1}]},
        expected_order_version=1,
        mutation_id="seg-1",
    )
    updated = next(
        item
        for item in outcome.result.comparisons[0].proposals
        if item.supplier_id == outcome.result.comparisons[0].selected_supplier_id
    )
    assert updated.segments[0].parts[0].box_id == "BX56"
    assert updated.total_cents is not None
    assert updated.total_cents != old_total


def test_segment_change_with_invalid_box_is_rejected(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    _comparison, proposal = _selected(created)
    unit_id = proposal.segments[0].segment.unit_id

    with pytest.raises(DomainError) as exc:
        save_change(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            order_id=ORDER_ID,
            changes={"segments": [{"unit_id": unit_id, "box_id": "BX999", "n_boxes": 1}]},
            expected_order_version=1,
        )
    assert exc.value.code == "PACKING_INVALID"
    assert get_batch_result(db_session, created.batch.id)[0].revision_no == 0


def test_manual_release_with_price(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))

    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={
            "manual": {
                "segments": [
                    {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": "150.00"}
                ]
            }
        },
        expected_order_version=1,
        mutation_id="manual-1",
        reason="人工补价确认",
    )
    comparison = outcome.result.comparisons[0]
    selected = next(
        item for item in comparison.proposals if item.supplier_id == comparison.selected_supplier_id
    )
    assert selected.manual_quote is not None and selected.manual_quote.released
    assert selected.manual_quote.source == "人工填写单价"
    assert selected.total_cents == 15000
    summary = outcome.result.cost_summary
    assert summary.current_cents == 15000
    assert summary.covered == 1
    assert summary.manual_released == 1


def test_manual_requires_reason(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    with pytest.raises(DomainError) as exc:
        save_change(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            order_id=ORDER_ID,
            changes={
                "manual": {
                    "segments": [
                        {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1}
                    ]
                }
            },
            expected_order_version=1,
        )
    assert exc.value.code == "REASON_REQUIRED"


def test_manual_uses_real_rate_when_price_absent(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={
            "manual": {
                "segments": [{"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1}]
            }
        },
        expected_order_version=1,
        reason="人工指定箱型",
    )
    comparison = outcome.result.comparisons[0]
    selected = next(
        item for item in comparison.proposals if item.supplier_id == comparison.selected_supplier_id
    )
    assert selected.manual_quote is not None
    assert selected.manual_quote.source == "人工指定"
    assert selected.total_cents is not None and selected.total_cents > 0


def test_release_creates_released_revision_and_is_idempotent(db_session, tmp_path) -> None:
    from alds.application.batches import release_batch

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))

    released = release_batch(
        db_session, actor=account.id, batch_id=created.batch.id, reason="批次放行"
    )
    assert released.kind == "released"
    assert released.revision_no == 1

    again = release_batch(
        db_session, actor=account.id, batch_id=created.batch.id, reason="再次放行"
    )
    assert again.revision_no == released.revision_no

    with pytest.raises(DomainError) as exc:
        release_batch(db_session, actor=account.id, batch_id=created.batch.id, reason="")
    assert exc.value.code == "REASON_REQUIRED"


def _compat_batch(db_session, account, tmp_path, rows):
    datasets = _datasets(
        db_session, account.id, tmp_path, orders_content=_order_rows(rows)
    )
    return _create(db_session, account.id, datasets)


def test_address_conflict_requires_review_and_blocks_release(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _compat_batch(
        db_session,
        account,
        tmp_path,
        [
            _order_values(qty=5, hospital_address="北京市朝阳区甲路 1 号"),
            _order_values(qty=5, hospital_address="北京市海淀区乙路 2 号"),
        ],
    )
    comparison = created.result.comparisons[0]
    assert comparison.review_required
    assert not comparison.bookable
    assert any("收货地址" in reason for reason in comparison.review_reasons)

    with pytest.raises(DomainError) as exc:
        release_batch(
            db_session, actor=account.id, batch_id=created.batch.id, reason="放行"
        )
    assert exc.value.code == "BATCH_NOT_BOOKABLE"


def test_date_conflict_requires_review(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _compat_batch(
        db_session,
        account,
        tmp_path,
        [
            _order_values(qty=5, arrival_time="2026-12-10 10:00"),
            _order_values(qty=5, arrival_time="2026-12-11 10:00"),
        ],
    )
    comparison = created.result.comparisons[0]
    assert comparison.review_required
    assert any("到货日期" in reason for reason in comparison.review_reasons)


def test_excluded_line_blocks_booking(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _compat_batch(
        db_session,
        account,
        tmp_path,
        [
            _order_values(qty=5),
            _order_values(qty=5, zone_raw="常温"),
        ],
    )
    comparison = created.result.comparisons[0]
    assert comparison.has_excluded_lines
    assert not comparison.bookable
    assert any(anomaly.code == "ZONE_PARSE_ERROR" for anomaly in created.result.anomalies)

    with pytest.raises(DomainError) as exc:
        release_batch(
            db_session, actor=account.id, batch_id=created.batch.id, reason="放行"
        )
    assert exc.value.code == "BATCH_NOT_BOOKABLE"


def test_blank_unit_inherits_product_unit(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    comparison = created.result.comparisons[0]
    assert comparison.bookable
    assert comparison.segments[0].lines[0].unit == "盒"


def test_unit_mismatch_excludes_line(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _compat_batch(
        db_session, account, tmp_path, [_order_values(unit="瓶")]
    )
    comparison = created.result.comparisons[0]
    assert comparison.has_excluded_lines
    assert not comparison.bookable
    assert any(anomaly.code == "UNIT_MISMATCH" for anomaly in created.result.anomalies)


def test_manual_price_keeps_frozen_benchmark(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    best = created.result.cost_summary.best_cents
    worst = created.result.cost_summary.worst_cents

    outcome = save_change(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        order_id=ORDER_ID,
        changes={
            "manual": {
                "segments": [
                    {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": "1.00"}
                ]
            }
        },
        expected_order_version=1,
        reason="人工补价",
    )
    summary = outcome.result.cost_summary
    assert summary.current_cents == 100
    assert summary.best_cents == best
    assert summary.worst_cents == worst
    assert summary.manual_released == 1
    assert summary.benchmark_covered == 1


def test_release_rejects_stale_expected_revision(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))

    with pytest.raises(DomainError) as exc:
        release_batch(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            reason="放行",
            expected_revision_no=99,
        )
    assert exc.value.code == "REVISION_CONFLICT"


def test_segment_change_rejects_insufficient_boxes(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    datasets = _datasets(
        db_session,
        account.id,
        tmp_path,
        orders_content=_order_rows([_order_values(qty=20)]),
    )
    created = _create(db_session, account.id, datasets)
    _comparison, proposal = _selected(created)
    unit_id = proposal.segments[0].segment.unit_id

    with pytest.raises(DomainError) as exc:
        save_change(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            order_id=ORDER_ID,
            changes={"segments": [{"unit_id": unit_id, "box_id": "BX28", "n_boxes": 1}]},
            expected_order_version=1,
        )
    assert exc.value.code == "PACKING_INVALID"


def test_select_proposal_resolves_pending() -> None:
    from alds.application.batches import PackingContext, apply_change
    from alds.domain.models import (
        BatchResult,
        CostSummary,
        OrderComparison,
        Proposal,
    )
    from alds.domain.pricing import RateIndex
    from alds.domain.rules import RuleConfig

    cheap = Proposal(
        order_id="O1",
        supplier_id="S1",
        total_cents=4500,
        complete=True,
        proposal_id="S1-cheap",
        objective="cheapest",
        box_count=3,
    )
    few = Proposal(
        order_id="O1",
        supplier_id="S1",
        total_cents=10000,
        complete=True,
        proposal_id="S1-few",
        objective="fewest",
        box_count=1,
    )
    comparison = OrderComparison(
        order_id="O1",
        proposals=(few, cheap),
        selected_proposal_id=None,
        fewest_proposal_id=few.proposal_id,
        cheapest_proposal_id=cheap.proposal_id,
        selection_pending=True,
        benchmark_best_cents=4500,
        benchmark_worst_cents=10000,
    )
    result = BatchResult(
        comparisons=(comparison,),
        anomalies=(),
        cost_summary=CostSummary(None, 0, None, None, 0, 1, 0),
        supplier_ids=("S1",),
        order_ids=("O1",),
        engine_version="test",
        rule_version="test",
    )
    updated = apply_change(
        result,
        "O1",
        {"selected_proposal_id": cheap.proposal_id},
        rate_index=RateIndex(rates={}),
        volume_map={},
        packing=PackingContext({}, {}, (), {}, {}, Decimal("0.8"), RuleConfig()),
    )
    selected = updated.comparisons[0]
    assert selected.selected_proposal_id == cheap.proposal_id
    assert not selected.selection_pending
    assert updated.cost_summary.covered == 1
    assert updated.cost_summary.current_cents == 4500
    assert updated.cost_summary.pending_selection == 0


def test_release_blocks_pending_selection(db_session) -> None:
    from alds.adapters.persistence.models import Batch
    from alds.adapters.persistence.repositories import add_revision, set_order_version
    from alds.domain.models import (
        BatchResult,
        CostSummary,
        OrderComparison,
        Proposal,
    )
    from alds.domain.serialization import result_to_dict

    account = create_account(db_session, username="alice", password="correct-horse")
    cheap = Proposal(
        order_id="O1",
        supplier_id="S1",
        total_cents=4500,
        complete=True,
        proposal_id="S1-cheap",
        objective="cheapest",
        box_count=3,
    )
    few = Proposal(
        order_id="O1",
        supplier_id="S1",
        total_cents=10000,
        complete=True,
        proposal_id="S1-few",
        objective="fewest",
        box_count=1,
    )
    comparison = OrderComparison(
        order_id="O1",
        proposals=(few, cheap),
        fewest_proposal_id=few.proposal_id,
        cheapest_proposal_id=cheap.proposal_id,
        selection_pending=True,
        benchmark_best_cents=4500,
        benchmark_worst_cents=10000,
    )
    result = BatchResult(
        comparisons=(comparison,),
        anomalies=(),
        cost_summary=CostSummary(None, 0, None, None, 0, 1, 0),
        supplier_ids=("S1",),
        order_ids=("O1",),
        engine_version="test",
        rule_version="test",
    )
    batch = Batch(
        created_by=account.id,
        dataset_version_ids={},
        input_snapshot={},
        input_fingerprint="test",
        params={},
        engine_version="test",
        rule_version="test",
        rule_config={},
        status="open",
    )
    db_session.add(batch)
    db_session.flush()
    add_revision(
        db_session,
        batch_id=batch.id,
        revision_no=0,
        kind="draft",
        parent_revision_no=None,
        result_snapshot=result_to_dict(result),
        schema_version=2,
        created_by=account.id,
    )
    set_order_version(db_session, batch_id=batch.id, order_id="O1", version=1, revision_no=0)

    with pytest.raises(DomainError) as exc:
        release_batch(
            db_session, actor=account.id, batch_id=batch.id, reason="放行"
        )
    assert exc.value.code == "BATCH_NOT_BOOKABLE"
    assert "待选择" in str(exc.value.detail["orders"][0]["reasons"])


def test_release_rejects_outdated_snapshot(db_session) -> None:
    from alds.adapters.persistence.models import Batch
    from alds.adapters.persistence.repositories import add_revision, set_order_version

    account = create_account(db_session, username="alice", password="correct-horse")
    batch = Batch(
        created_by=account.id,
        dataset_version_ids={},
        input_snapshot={},
        input_fingerprint="test",
        params={},
        engine_version="test",
        rule_version="test",
        rule_config={},
        status="open",
    )
    db_session.add(batch)
    db_session.flush()
    add_revision(
        db_session,
        batch_id=batch.id,
        revision_no=0,
        kind="draft",
        parent_revision_no=None,
        result_snapshot={},
        schema_version=1,
        created_by=account.id,
    )
    set_order_version(db_session, batch_id=batch.id, order_id="O1", version=1, revision_no=0)

    with pytest.raises(DomainError) as exc:
        release_batch(db_session, actor=account.id, batch_id=batch.id, reason="放行")
    assert exc.value.code == "BATCH_SNAPSHOT_OUTDATED"


def test_batch_snapshot_protects_appointment_rows(db_session, tmp_path) -> None:
    import io

    from openpyxl import load_workbook

    from alds.adapters.persistence.models import DatasetVersion
    from alds.application.exports import export_revision

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    frozen = created.batch.input_snapshot["orders_raw"]
    assert frozen
    assert frozen[0]["hospital_address"] == "北京市朝阳区示例路 1 号"

    release_batch(db_session, actor=account.id, batch_id=created.batch.id, reason="放行")
    version_id = created.batch.dataset_version_ids["orders"][0]
    version = db_session.get(DatasetVersion, version_id)
    version.parsed_rows = [
        dict(row, hospital_address="被修改的地址") for row in version.parsed_rows
    ]
    db_session.flush()

    outcome = export_revision(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        revision_no=None,
        kind="appointment",
    )
    workbook = load_workbook(io.BytesIO(outcome.artifact.blob))
    sheet = workbook["原订单推荐信息"]
    header = [cell.value for cell in sheet[1]]
    address_column = header.index("医院地址") + 1
    assert sheet.cell(row=2, column=address_column).value == "北京市朝阳区示例路 1 号"


def test_appointment_export_survives_deleted_orders_version(db_session, tmp_path) -> None:
    from alds.adapters.persistence.models import DatasetVersion
    from alds.application.exports import export_revision

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    version_id = created.batch.dataset_version_ids["orders"][0]
    db_session.delete(db_session.get(DatasetVersion, version_id))
    db_session.flush()

    release_batch(db_session, actor=account.id, batch_id=created.batch.id, reason="放行")
    outcome = export_revision(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        revision_no=None,
        kind="appointment",
    )
    assert outcome.artifact.blob


def _two_order_batch(db_session, account, tmp_path):
    rows = [
        _order_values(center_sap="C1", qty=10),
        _order_values(center_sap="C2", qty=10, hospital_city="上海"),
    ]
    datasets = _datasets(
        db_session, account.id, tmp_path, orders_content=_order_rows(rows)
    )
    return _create(db_session, account.id, datasets)


def test_bulk_preview_commit_one_revision(db_session, tmp_path) -> None:
    from alds.adapters.persistence.repositories import latest_revision_no
    from alds.application.batches import commit_changes, preview_changes

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _two_order_batch(db_session, account, tmp_path)
    order_ids = ["P001|01|C1", "P001|01|C2"]
    items = [
        {
            "order_id": order_id,
            "expected_order_version": 1,
            "changes": {"selected_supplier": "S2"},
        }
        for order_id in order_ids
    ]

    preview = preview_changes(db_session, batch_id=created.batch.id, items=items)
    assert [item["status"] for item in preview.results] == ["applied", "applied"]
    assert len(preview.changed) == 2
    assert preview.revision_no == 0
    for order_id in order_ids:
        assert get_order_version(db_session, created.batch.id, order_id).version == 1

    outcome = commit_changes(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        items=items,
        mutation_id="bulk-1",
    )
    assert outcome.revision_no == 1
    assert len(outcome.changed) == 2
    for order_id in order_ids:
        assert get_order_version(db_session, created.batch.id, order_id).version == 2

    replay = commit_changes(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        items=items,
        mutation_id="bulk-1",
    )
    assert replay.idempotent is True
    assert replay.revision_no == 1

    stale = commit_changes(
        db_session,
        actor=account.id,
        batch_id=created.batch.id,
        items=items,
        mutation_id="bulk-2",
    )
    assert {item["status"] for item in stale.results} == {"conflict"}
    assert stale.changed == []
    assert latest_revision_no(db_session, created.batch.id) == 1


def test_bulk_manual_requires_reason(db_session, tmp_path) -> None:
    from alds.application.batches import commit_changes

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    items = [
        {
            "order_id": ORDER_ID,
            "expected_order_version": 1,
            "changes": {
                "manual": {
                    "segments": [
                        {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1}
                    ]
                }
            },
        }
    ]
    with pytest.raises(DomainError) as exc:
        commit_changes(
            db_session,
            actor=account.id,
            batch_id=created.batch.id,
            items=items,
            mutation_id="bulk-manual",
        )
    assert exc.value.code == "REASON_REQUIRED"


def test_order_options_payload(db_session, tmp_path) -> None:
    from alds.application.batches import order_options

    account = create_account(db_session, username="alice", password="correct-horse")
    created = _create(db_session, account.id, _datasets(db_session, account.id, tmp_path))
    options = order_options(
        db_session, batch_id=created.batch.id, order_id=ORDER_ID
    )
    assert {item["supplier_id"] for item in options["suppliers"]} == {"S1", "S2"}
    assert options["zones"][0]["zone_id"] == "Z_2_8"
    assert options["boxes"]["S1"]["Z_2_8"]
    assert any(box["has_rate"] for box in options["boxes"]["S1"]["Z_2_8"])
