"""主数据接口。"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from alds.adapters.persistence.collaboration import encode, write_context
from alds.adapters.spreadsheets.templates import build_template
from alds.api.dependencies import (
    get_dataset_service,
    get_maintenance_service,
    get_order_session,
    require_maintenance,
)
from alds.api.schemas.datasets import (
    DatasetKind,
    DatasetPreview,
    DatasetStatus,
    DatasetStatusResponse,
    ImportResult,
)
from alds.api.schemas.simulations import CalculationSettings, DurationLimit
from alds.application import master_center as center
from alds.application import quote_pages
from alds.application.datasets import DatasetService
from alds.application.master_data import OrderIssue, duration_impact, lost_routes
from alds.application.orders import OrderSession
from alds.domain.master import business_key, normalized_row
from alds.shared.errors import AppError

router = APIRouter()
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/datasets", response_model=DatasetStatusResponse)
def list_datasets(
    request: Request,
    service: DatasetService = Depends(get_dataset_service),
    orders: OrderSession = Depends(get_order_session),
) -> DatasetStatusResponse:
    revision = service.repository.revision()
    overview = service.overview()
    if revision and service.repository.revision() != revision:
        raise AppError("STALE_DATA", "主数据正在更新，请刷新", 409)
    return DatasetStatusResponse(
        master_revision=revision or None,
        origins=overview.origins,
        box_count=overview.box_count,
        sap_count=overview.sap_count,
        suppliers=overview.suppliers,
        order_summary=orders.summary(),
        workspace_id=request.state.workspace.workspace_id,
        temperatures=overview.temperatures,
        sample_mode=request.state.workspace is not request.state.workspaces.original,
        datasets=[
            DatasetStatus(
                kind=status.kind,
                label=status.label,
                columns=status.columns,
                version=status.version,
                required=status.required,
                loaded=status.loaded,
                row_count=status.row_count,
                blocked_count=status.blocked_count,
                disabled_count=status.disabled_count,
                available_count=status.available_count,
                updated_at=status.updated_at,
                source=status.source,
            )
            for status in overview.statuses
        ],
        missing=[
            status.kind for status in overview.statuses if status.required and not status.loaded
        ],
    )


@router.get("/datasets/suppliers")
def suppliers(service: DatasetService = Depends(get_dataset_service)) -> list[str]:
    return service.suppliers()


class ReviewLine(BaseModel):
    plan_id: str
    center_id: str
    center_sap: str
    drug_sap: str
    unit: str
    hospital_city: str
    hospital_address: str = ""
    arrival_time: str = ""
    zone_raw: str


@router.post("/datasets/review")
def review_draft(
    rows: list[ReviewLine],
    origin: str = Body(),
    suppliers: list[str] = Body(),
    service: DatasetService = Depends(get_dataset_service),
) -> list[OrderIssue]:
    return service.review([r.model_dump() for r in rows], origin, suppliers)


@router.post(
    "/datasets/review/export",
    response_class=Response,
    responses={200: {"content": {_XLSX: {"schema": {"type": "string", "format": "binary"}}}}},
)
def export_review(
    rows: list[ReviewLine],
    origin: str = Body(),
    suppliers: list[str] = Body(),
    service: DatasetService = Depends(get_dataset_service),
) -> Response:
    filename = quote("待维护清单.xlsx", safe="")
    return Response(
        service.export_review([r.model_dump() for r in rows], origin, suppliers),
        media_type=_XLSX,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post("/datasets/validate")
def validate(
    orders: OrderSession = Depends(get_order_session),
    service: DatasetService = Depends(get_dataset_service),
    origin: str = "苏州",
) -> list[str]:
    return service.validate(orders.rows(), origin)


@router.post("/datasets/{kind}/import", response_model=ImportResult)
def import_dataset(
    kind: DatasetKind,
    service: DatasetService = Depends(get_maintenance_service),
    files: list[UploadFile] = File(...),
) -> ImportResult:
    payloads = [(upload.filename or "upload", upload.file.read()) for upload in files]
    result = service.import_files(kind, payloads)
    return ImportResult(
        kind=result.kind,
        imported=result.imported,
        replaced=result.replaced,
        warnings=result.warnings,
        added_temperatures=result.added_temperatures,
    )


@router.get("/datasets/{kind}/preview", response_model=DatasetPreview)
def preview_dataset(
    kind: DatasetKind,
    offset: int = Query(default=0, ge=0),
    service: DatasetService = Depends(get_maintenance_service),
) -> DatasetPreview:
    result = service.preview(kind, offset)
    return DatasetPreview(
        kind=result.kind,
        version=result.version,
        page_size=result.page_size,
        columns=result.columns,
        rows=result.rows,
        total=result.total,
    )


@router.delete("/datasets/{kind}", status_code=204)
def clear_dataset(
    kind: DatasetKind,
    service: DatasetService = Depends(get_maintenance_service),
) -> Response:
    service.clear(kind)
    return Response(status_code=204)


@router.get("/templates/{kind}")
def download_template(
    kind: DatasetKind,
    service: DatasetService = Depends(get_dataset_service),
) -> StreamingResponse:
    filename, content = service.template(kind)
    return StreamingResponse(
        BytesIO(content),
        media_type=_XLSX,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )


@router.patch("/datasets/{kind}/rows/{index}", status_code=204)
def edit_row(
    kind: DatasetKind,
    index: int,
    before: list[str],
    values: list[str],
    expected_version: int | None = Body(default=None, ge=1),
    service: DatasetService = Depends(get_maintenance_service),
) -> None:
    service.edit(kind, index, before, values, expected_version)


@router.get("/datasets/{kind}/export")
def export_master(
    kind: DatasetKind, service: DatasetService = Depends(get_maintenance_service)
) -> Response:
    return Response(
        service.export(kind),
        headers={"Content-Disposition": f"attachment; filename={kind.value}.xlsx"},
        media_type=_XLSX,
    )


@router.get("/datasets/temperatures")
def temperatures(service: DatasetService = Depends(get_dataset_service)) -> list[str]:
    return service.temperatures()


@router.put("/datasets/temperatures")
def update_temperatures(
    before: list[str],
    values: list[str],
    orders: OrderSession = Depends(get_order_session),
    service: DatasetService = Depends(get_maintenance_service),
) -> list[str]:
    return service.replace_temperatures(before, values, orders.rows())


@router.post("/datasets/{kind}/rows", status_code=204)
def add_row(
    kind: DatasetKind,
    values: list[str],
    expected_version: int = Body(ge=0),
    service: DatasetService = Depends(get_maintenance_service),
) -> None:
    service.edit(kind, None, [], values, expected_version)


@router.delete("/datasets/{kind}/rows/{index}", status_code=204)
def delete_row(
    kind: DatasetKind,
    index: int,
    before: list[str],
    expected_version: int = Body(ge=1),
    service: DatasetService = Depends(get_maintenance_service),
) -> None:
    service.edit(kind, index, before, None, expected_version)


@router.get("/master")
def master_center(
    request: Request, service: DatasetService = Depends(get_maintenance_service)
) -> dict[str, object]:
    revision, data, settings, options = center.load(service.repository)
    meta: dict[str, object] = {}
    if request.headers.get("X-ALDS-Page") == "1":
        meta["quote_count"] = len(data["quotes"])
        counts = Counter(quote_pages.box_key(row) for row in data["quotes"])
        meta["quote_refs"] = [[*key, n] for key, n in counts.items()]
        data["quotes"] = []
    return dict(
        revision=revision,
        settings=CalculationSettings.model_validate(settings),
        box_options=options,
        **meta,
        data=data,
        workspace=request.state.workspace.workspace_id,
        sample=request.state.workspace is not request.state.workspaces.original,
    )


@router.post("/master/page")
def quote_page(
    request: Request,
    body: quote_pages.QuotePage,
    service: DatasetService = Depends(get_maintenance_service),
) -> dict[str, object]:
    # Cache only the published, unfiltered view. Never retain user edits or sample data.
    repo = service.repository
    current = repo.revision()
    view = getattr(request.app.state, "quote_view", None)
    if current and current == body.revision and view and view[0] == current:
        _, data, metadata = view
        if body == quote_pages.QuotePage(revision=current, page=body.page):
            return quote_pages.slice_published(data["quotes"], metadata, body.page)
    else:
        revision, data, _, _ = center.load(repo)
        if body.revision != revision:
            raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
        if current and body == quote_pages.QuotePage(revision=revision, page=body.page):
            result = quote_pages.page(data, body)
            metadata = {k: result[k] for k in ("total", "count", "blocked", "choices")}
            request.app.state.quote_view = (revision, data, metadata)
            return result
    return quote_pages.page(data, body)


@router.post("/master/duration-impact")
def preview_duration(
    revision: str = Body(...),
    limit: DurationLimit = Body(...),
    geo: list[center.Row] | None = Body(None),
    quotes: list[center.Row] | None = Body(None),
    quote_changes: quote_pages.QuoteChanges | None = Body(None),
    service: DatasetService = Depends(get_maintenance_service),
) -> dict[str, object]:
    current, data, settings, _ = center.load(service.repository)
    if revision != current:
        raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
    if quote_changes is not None:
        center.check(quotes is None, "请单独提交报价变更")
        quotes = quote_changes.apply(data["quotes"])
    models = data["geo"] if geo is None else [normalized_row("geo", r) for r in geo]
    rows = data["quotes"] if quotes is None else [normalized_row("quotes", r) for r in quotes]
    new_limit = limit.model_dump(mode="json")
    previous_limit = settings.get("rules", {}).get("duration_limit")
    lost = lost_routes(data, {"geo": models, "quotes": rows}, previous_limit, new_limit)
    summary = duration_impact(models, rows, new_limit)
    previous_warnings = duration_impact(
        data["geo"], data["quotes"], previous_limit or {"enabled": False, "rules": []}
    )["warnings"]
    return dict(
        **summary,
        lost=lost,
        new_warnings=[w for w in summary["warnings"] if w not in previous_warnings],
    )


@router.get("/master/logs")
def master_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: DatasetService = Depends(get_maintenance_service),
) -> dict[str, object]:
    return service.repository.change_log(limit, offset)


@router.put("/master")
def save_center(
    request: Request,
    revision: str = Body(...),
    data: center.Tables | None = Body(None),
    imported_keys: dict[str, list[str]] | None = Body(None),
    quote_changes: quote_pages.QuoteChanges | None = Body(None),
    settings: CalculationSettings | None = Body(None),
    orders: OrderSession = Depends(get_order_session),
    service: DatasetService = Depends(get_maintenance_service),
) -> dict[str, object]:
    if (
        settings
        and not service.repository.calculation_settings()
        and settings == CalculationSettings()
        and data is not None
    ):
        settings = None
    if write := write_context.get():
        write_context.set(replace(write, master=revision))
    if quote_changes is not None:
        if data is None or "quotes" in data:
            raise AppError("INVALID_MASTER", "请单独提交报价变更", 422)
        current, tables, _, _ = center.load(service.repository)
        if current != revision:
            raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
        data = {**tables, **data, "quotes": quote_changes.apply(tables["quotes"])}
    if center.save(
        service.repository,
        revision,
        data,
        orders.rows(),
        request.state.workspace is not request.state.workspaces.original,
        settings.model_dump(mode="json", exclude={"strategy"}) if settings else None,
        imported_keys,
    ):
        service.invalidate()
    return master_center(request, service)


@router.post("/master/{tab}/preview", dependencies=[Depends(require_maintenance)])
def preview_center(
    request: Request, tab: center.Tab, file: UploadFile = File(...)
) -> list[center.Row]:
    rows = center.preview(tab, file.filename or "", file.file.read())
    if write_context.get():
        with request.app.state.calculations.connect() as db:
            parked = {
                r[0]
                for r in db.execute("SELECT identity FROM disabled_master WHERE kind=?", (tab,))
            }
        for row in rows:
            key = encode(business_key(tab, row))
            if key in parked:
                row["_disabled"] = key
    return rows


@router.get("/master/{tab}/template")
def center_template(
    tab: center.Tab, service: DatasetService = Depends(get_maintenance_service)
) -> Response:
    labels = center.COLUMNS[tab]
    return Response(
        build_template("基础主数据", list(labels), labels, temperatures=service.temperatures()),
        media_type=_XLSX,
        headers={"Content-Disposition": f"attachment; filename=ALDS-{tab}.xlsx"},
    )
