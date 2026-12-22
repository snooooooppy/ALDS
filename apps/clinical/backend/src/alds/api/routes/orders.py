"""当次订单接口（进程内存）。"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import StreamingResponse

from alds.adapters.persistence.collaboration import write_context
from alds.adapters.spreadsheets.templates import build_template
from alds.api.dependencies import get_dataset_service, get_order_session, require_maintenance
from alds.api.schemas.orders import (
    DimensionItem,
    DimensionUpdate,
    OrderImportResult,
    OrderListResponse,
    OrderRow,
    OrderRowsUpdate,
)
from alds.application.datasets import DatasetService
from alds.application.dimensions import dimension_items, product_version, update_dimensions
from alds.application.orders import OrderSession
from alds.domain import schema
from alds.shared.errors import AppError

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
    rows = request.state.workspaces.switch(True)
    return OrderImportResult(orders=_to_models(rows), imported=len(rows), warnings=[])


@router.delete("/orders/sample", response_model=OrderListResponse)
def exit_sample(request: Request) -> OrderListResponse:
    request.state.workspaces.switch(False)
    return list_orders(
        request.state.workspaces.original.orders, request.state.workspaces.original.datasets
    )


@router.post("/orders/import", response_model=OrderImportResult)
def import_orders(
    request: Request,
    check_duplicate: bool = False,
    file: UploadFile = File(...),
    session: OrderSession = Depends(get_order_session),
) -> OrderImportResult:
    warnings: list[str] = []
    content = file.file.read()
    filename = file.filename or "orders.xlsx"
    write = write_context.get()
    target = OrderSession() if write else session
    rows = target.import_file(filename, content, warnings=warnings)
    batch = None
    if write:
        batch = request.app.state.journal.create(
            write.owner, filename, content, rows, warnings, check_duplicate
        )
    return OrderImportResult(
        batch_id=batch, orders=_to_models(rows), imported=len(rows), warnings=warnings
    )


@router.get("/orders", response_model=OrderListResponse)
def list_orders(
    session: OrderSession = Depends(get_order_session),
    service: DatasetService = Depends(get_dataset_service),
) -> OrderListResponse:
    rows, filename, revision, warnings, temporary = session.snapshot()
    products = service.repository.latest("pv")
    items = dimension_items(rows, temporary, products.rows if products else ())
    return OrderListResponse(
        rows=_to_models(rows),
        filename=filename,
        revision=revision,
        warnings=warnings,
        product_version=product_version(products),
        dimension_items=[DimensionItem.model_validate(item) for item in items],
    )


@router.put("/orders", response_model=OrderListResponse)
def update_orders(
    payload: OrderRowsUpdate,
    service: DatasetService = Depends(get_dataset_service),
    session: OrderSession = Depends(get_order_session),
) -> OrderListResponse:
    if write_context.get() and not session.batch:
        raise AppError("BATCH_REQUIRED", "请先选择批次", 409)
    rows = [{key: str(value) for key, value in row.model_dump().items()} for row in payload.rows]
    session.replace(rows, payload.revision)
    return list_orders(session, service)


@router.put("/orders/dimensions", response_model=OrderListResponse)
def set_dimensions(
    request: Request,
    payload: DimensionUpdate,
    service: DatasetService = Depends(get_dataset_service),
    session: OrderSession = Depends(get_order_session),
) -> OrderListResponse:
    if payload.action == "publish":
        require_maintenance(request)
    if write := write_context.get():
        if not session.batch:
            raise AppError("BATCH_REQUIRED", "请先选择批次", 409)
        write_context.set(replace(write, revision=str(payload.revision)))
    update_dimensions(
        session,
        service.repository,
        revision=payload.revision,
        product_version_expected=payload.product_version,
        sap_code=payload.sap_code,
        action=payload.action,
        dimensions=payload.dimensions.model_dump() if payload.dimensions else None,
        name=payload.name,
        temperature=payload.temperature,
        sample=request.state.workspace is not request.state.workspaces.original,
    )
    if (
        payload.action == "publish"
        and request.state.user
        and request.state.workspace is request.state.workspaces.original
    ):
        request.app.state.personal.master_changed()
    return list_orders(session, service)
