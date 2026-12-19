"""Only the full ticket tariff and supplier ID rank complete offers."""

from alds.domain.selection import proposal_key


def test_price_is_numeric_and_ties_do_not_prefer_one_carton() -> None:
    offers = [
        {"supplier_id": "C", "total_amount": "100.00", "lines": [{"n_boxes": 1}]},
        {"supplier_id": "B", "total_amount": "90.00", "lines": [{"n_boxes": 1}]},
        {"supplier_id": "A", "total_amount": "90.00", "lines": [{"n_boxes": 2}]},
    ]
    assert [p["supplier_id"] for p in sorted(offers, key=proposal_key)] == ["A", "B", "C"]
