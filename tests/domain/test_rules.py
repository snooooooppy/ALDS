from decimal import Decimal

import pytest

from alds.domain.rules import (
    BatchParams,
    RuleConfig,
    cents_to_str,
    from_cents,
    quantize_yuan,
    to_cents,
)


@pytest.mark.parametrize(
    ("value", "cents"),
    [
        (Decimal("0.005"), 1),
        (Decimal("0.004"), 0),
        (Decimal("864.90"), 86490),
        (Decimal("1450.80"), 145080),
        (Decimal("12.344"), 1234),
        (Decimal("12.345"), 1235),
    ],
)
def test_money_rounding(value: Decimal, cents: int) -> None:
    assert to_cents(quantize_yuan(value)) == cents
    assert from_cents(cents) == Decimal(cents) / 100
    assert cents_to_str(cents) == f"{Decimal(cents) / 100:.2f}"


def test_batch_params_validation() -> None:
    params = BatchParams(alpha=Decimal("0.8"), origin_city="苏州", supplier_ids=("S1",))
    assert params.to_json()["alpha"] == "0.8"
    assert BatchParams.from_json(params.to_json()) == params

    with pytest.raises(ValueError):
        BatchParams(alpha=Decimal("0"))
    with pytest.raises(ValueError):
        BatchParams(alpha=Decimal("1.1"))
    with pytest.raises(ValueError):
        BatchParams(origin_city="  ")


def test_rule_config_is_versioned() -> None:
    config = RuleConfig()
    assert config.engine_version
    assert config.rule_version
