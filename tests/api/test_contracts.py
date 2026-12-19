from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from alds.api.openapi import build_openapi
from alds.api.schemas.common import ApiModel, Identifier, Money
from alds.api.schemas.orders import OrderRow
from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings


class _Amount(ApiModel):
    amount: Money


class _Code(ApiModel):
    code: Identifier


def _order_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "plan_id": "P001",
        "center_id": "01",
        "center_sap": "0010000709",
        "drug_name": "示例药品",
        "drug_sap": "CN04-IBI363019",
        "zone_raw": "2-8℃",
        "unit": "盒",
        "qty": 10,
        "hospital_city": "北京",
        "hospital_name": "示例医院",
    }
    payload.update(overrides)
    return payload


def test_money_serializes_fixed_point_string() -> None:
    model = _Amount(amount=Decimal("12.3"))

    assert json.loads(model.model_dump_json()) == {"amount": "12.30"}
    assert _Amount.model_validate({"amount": "12.345"}).amount == Decimal("12.345")


@pytest.mark.parametrize("value", ["abc", "", True])
def test_money_rejects_invalid(value: object) -> None:
    with pytest.raises(ValidationError):
        _Amount.model_validate({"amount": value})


def test_identifier_preserves_leading_zeros() -> None:
    assert _Code(code="0010000709").code == "0010000709"


def test_order_requires_positive_integer_quantity() -> None:
    assert OrderRow.model_validate(_order_payload()).qty == 10

    with pytest.raises(ValidationError):
        OrderRow.model_validate(_order_payload(qty=0))
    with pytest.raises(ValidationError):
        OrderRow.model_validate(_order_payload(qty=1.5))


def test_order_forbids_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        OrderRow.model_validate(_order_payload(unexpected="x"))


def test_openapi_exposes_contract_models(tmp_path: Path) -> None:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(tmp_path),
    )
    schema = build_openapi(create_app(settings))
    names = schema["components"]["schemas"]

    for name in (
        "OrderRow",
        "SimulationResponse",
        "CostSummary",
        "ErrorResponse",
        "ExportRequest",
        "DatasetKind",
        "StatusKind",
    ):
        assert name in names

    fields = names["CostSummary"]["properties"]
    for key in (
        "current",
        "benchmark_mean",
        "benchmark_saving",
        "pool_alternative",
        "pool_difference",
    ):
        assert '"type": "string"' in json.dumps(fields[key])
    assert {"benchmark_count", "pool_count"} <= fields.keys()
    assert not {"best", "worst", "gap"} & fields.keys()
    assert "max_box_count" in names["SegmentResult"]["properties"]
    assert "optimality" not in names["SegmentResult"]["properties"]
