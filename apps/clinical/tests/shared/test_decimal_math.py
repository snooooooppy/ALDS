from __future__ import annotations

from decimal import Decimal

import pytest

from alds.shared.decimal_math import from_cents, money_str, parse_money, to_cents


def test_money_rounds_half_up() -> None:
    assert money_str(Decimal("1.005")) == "1.01"
    assert money_str(Decimal("1.004")) == "1.00"


def test_cents_roundtrip() -> None:
    assert to_cents(Decimal("12.345")) == 1235
    assert from_cents(1235) == Decimal("12.35")


def test_parse_money_accepts_numbers_and_strings() -> None:
    assert parse_money("12.3") == Decimal("12.3")
    assert parse_money(12) == Decimal("12")
    assert parse_money(12.5) == Decimal("12.5")


@pytest.mark.parametrize("value", ["", "abc", True, None, object()])
def test_parse_money_rejects_invalid(value: object) -> None:
    with pytest.raises(ValueError):
        parse_money(value)
