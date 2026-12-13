import io

from openpyxl import load_workbook

from alds.adapters.spreadsheets.workbooks import appointment_workbook

SEGMENT = {
    "unit_id": "U1",
    "order_id": "O1",
    "zone_id": "Z_2_8",
    "zone_label": "2-8℃",
    "lines": [],
    "qty_total": 10,
    "total_volume_l": "5",
    "max_unit_volume_l": "1",
    "project_id": "P1",
    "price_zone_group_id": "G1",
    "origin_city": "苏州",
    "dest_city": "北京",
    "business_date": "2026-12-10",
    "origin_source": "default",
}

PROPOSAL = {
    "proposal_id": "P1",
    "supplier_id": "S1",
    "complete": True,
    "total_cents": 30000,
    "manual_quote": None,
    "segments": [
        {
            "segment": SEGMENT,
            "parts": [
                {"box_id": "BX28", "n_boxes": 1, "band_id": "V2", "amount_cents": 10000},
                {"box_id": "BX56", "n_boxes": 2, "band_id": "V3", "amount_cents": 20000},
            ],
            "amount_cents": 30000,
        }
    ],
}


def _snapshot(*, with_proposal_id: bool) -> dict:
    proposal = dict(PROPOSAL)
    comparison = {
        "order_id": "O1",
        "selected_supplier_id": "S1",
        "proposals": [proposal],
    }
    if with_proposal_id:
        comparison["selected_proposal_id"] = "P1"
    else:
        proposal.pop("proposal_id")
    return {"comparisons": [comparison]}


def _load(snapshot: dict):
    blob = appointment_workbook(snapshot, [{"order_id": "O1"}])
    return load_workbook(io.BytesIO(blob))


def test_appointment_detail_splits_by_box_type_and_reconciles() -> None:
    workbook = _load(_snapshot(with_proposal_id=True))
    detail = workbook["供应商预约信息"]
    rows = {
        detail.cell(row=row, column=8).value: detail.cell(row=row, column=9).value
        for row in range(2, detail.max_row + 1)
    }
    assert rows == {"BX28": 1, "BX56": 2}

    amounts = [
        detail.cell(row=row, column=11).value for row in range(2, detail.max_row + 1)
    ]
    assert amounts == ["100.00", "200.00"]

    summary = workbook["箱型数量汇总"]
    summary_rows = {
        summary.cell(row=row, column=2).value: summary.cell(row=row, column=3).value
        for row in range(2, summary.max_row + 1)
    }
    assert summary_rows == {"BX28": 1, "BX56": 2}


def test_appointment_falls_back_for_old_snapshot() -> None:
    workbook = _load(_snapshot(with_proposal_id=False))
    detail = workbook["供应商预约信息"]
    assert detail.max_row == 3
    assert detail.cell(row=2, column=8).value == "BX28"
    assert detail.cell(row=3, column=8).value == "BX56"
