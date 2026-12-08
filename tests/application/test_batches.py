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
    save_change,
)
from alds.application.datasets import import_dataset
from alds.domain.errors import DomainError
from alds.domain.inputs import freeze_inputs, thaw_inputs
from alds.domain.rules import BatchParams

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ORDER_ID = "P001|01|SAPC1"


def _order_csv(qty: int = 10) -> bytes:
    header = [field.cn for field in ORDER_FIELDS]
    values = {
        "plan_id": "P001",
        "center_id": "01",
        "center_sap": "SAPC1",
        "sap_code": "CN05-IBI363010",
        "drug_name": "注射用重组蛋白A",
        "zone_raw": "2-8℃",
        "qty": str(qty),
        "hospital_city": "北京",
    }
    row = [values.get(field.key, "") for field in ORDER_FIELDS]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerow(row)
    return buffer.getvalue().encode("utf-8-sig")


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


def _datasets(db, account_id: int, tmp_path, *, s1_price: str | None = None) -> dict:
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
            filename="orders.csv", content=_order_csv(),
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


def test_segment_change_without_rate_is_rejected(db_session, tmp_path) -> None:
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
    assert exc.value.code == "NO_RATE_FOR_BOX"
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
