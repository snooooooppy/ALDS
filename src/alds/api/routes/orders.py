"""当次订单接口（进程内存）。"""

from __future__ import annotations

from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import StreamingResponse

from alds.adapters.spreadsheets.templates import build_template
from alds.api.dependencies import get_dataset_service, get_order_session
from alds.api.schemas.orders import (
    OrderImportResult,
    OrderListResponse,
    OrderRow,
    OrderRowsUpdate,
)
from alds.application.datasets import DatasetService
from alds.application.orders import OrderSession
from alds.domain import schema

router = APIRouter()


def _to_models(rows: list[dict[str, str]]) -> list[OrderRow]:
    return [OrderRow.model_validate(row) for row in rows]


@router.get("/orders/template")
def order_template(service: DatasetService = Depends(get_dataset_service)) -> StreamingResponse:
    columns = list(schema.ORDER_COLUMNS)
    content = build_template(
        "待分析订单信息",
        columns,
        {column: column for column in columns},
        temperatures=service.temperatures(),
    )
    filename = "待分析订单信息模板.xlsx"
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )


@router.post("/orders/sample", response_model=OrderImportResult)
def load_sample_orders(request: Request) -> OrderImportResult:
    rows = request.app.state.workspaces.switch(True)
    return OrderImportResult(orders=_to_models(rows), imported=len(rows), warnings=[])


@router.delete("/orders/sample", response_model=OrderListResponse)
def exit_sample(request: Request) -> OrderListResponse:
    request.app.state.workspaces.switch(False)
    return list_orders(request.app.state.workspaces.original.orders)


@router.post("/orders/import", response_model=OrderImportResult)
async def import_orders(
    file: UploadFile = File(...),
    session: OrderSession = Depends(get_order_session),
) -> OrderImportResult:
    warnings: list[str] = []
    rows = session.import_file(file.filename or "orders.xlsx", await file.read(), warnings=warnings)
    return OrderImportResult(orders=_to_models(rows), imported=len(rows), warnings=warnings)


@router.get("/orders", response_model=OrderListResponse)
def list_orders(session: OrderSession = Depends(get_order_session)) -> OrderListResponse:
    rows, filename, revision, warnings = session.snapshot()
    return OrderListResponse(
        rows=_to_models(rows), filename=filename, revision=revision, warnings=warnings
    )


@router.put("/orders", response_model=OrderListResponse)
def update_orders(
    payload: OrderRowsUpdate,
    session: OrderSession = Depends(get_order_session),
) -> OrderListResponse:
    rows = [{key: str(value) for key, value in row.model_dump().items()} for row in payload.rows]
    session.replace(rows, payload.revision)
    return list_orders(session)
