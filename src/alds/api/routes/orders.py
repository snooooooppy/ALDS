"""当次订单接口（进程内存）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from alds.api.dependencies import get_order_session
from alds.api.schemas.orders import (
    OrderImportResult,
    OrderListResponse,
    OrderRow,
    OrderRowsUpdate,
)
from alds.application.orders import OrderSession

router = APIRouter()


def _to_models(rows: list[dict[str, str]]) -> list[OrderRow]:
    return [OrderRow.model_validate(row) for row in rows]


@router.post("/orders/import", response_model=OrderImportResult)
async def import_orders(
    file: UploadFile = File(...),
    session: OrderSession = Depends(get_order_session),
) -> OrderImportResult:
    rows = session.import_file(file.filename or "orders.xlsx", await file.read())
    return OrderImportResult(orders=_to_models(rows), imported=len(rows), warnings=[])


@router.get("/orders", response_model=OrderListResponse)
def list_orders(session: OrderSession = Depends(get_order_session)) -> OrderListResponse:
    return OrderListResponse(rows=_to_models(session.rows()))


@router.put("/orders", response_model=OrderListResponse)
def update_orders(
    payload: OrderRowsUpdate,
    session: OrderSession = Depends(get_order_session),
) -> OrderListResponse:
    rows = [{key: str(value) for key, value in row.model_dump().items()} for row in payload.rows]
    return OrderListResponse(rows=_to_models(session.replace(rows)))
