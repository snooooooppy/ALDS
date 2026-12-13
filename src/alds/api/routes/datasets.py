"""配套数据与基础字典接口。"""

from __future__ import annotations

from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import Response, StreamingResponse

from alds.api.dependencies import get_dataset_service
from alds.api.schemas.datasets import (
    DatasetKind,
    DatasetPreview,
    DatasetStatus,
    DatasetStatusResponse,
    ImportResult,
)
from alds.application.datasets import DatasetService

router = APIRouter()


@router.get("/datasets", response_model=DatasetStatusResponse)
def list_datasets(
    service: DatasetService = Depends(get_dataset_service),
) -> DatasetStatusResponse:
    statuses = service.statuses()
    return DatasetStatusResponse(
        datasets=[
            DatasetStatus(
                kind=status.kind,
                label=status.label,
                required=status.required,
                loaded=status.loaded,
                row_count=status.row_count,
                updated_at=status.updated_at,
                source=status.source,
            )
            for status in statuses
        ],
        missing=[status.kind for status in statuses if status.required and not status.loaded],
    )


@router.post("/datasets/{kind}/import", response_model=ImportResult)
async def import_dataset(
    kind: DatasetKind,
    service: DatasetService = Depends(get_dataset_service),
    files: list[UploadFile] = File(...),
) -> ImportResult:
    payloads = [(upload.filename or "upload", await upload.read()) for upload in files]
    result = service.import_files(kind, payloads)
    return ImportResult(
        kind=result.kind,
        imported=result.imported,
        replaced=result.replaced,
        warnings=result.warnings,
    )


@router.get("/datasets/{kind}/preview", response_model=DatasetPreview)
def preview_dataset(
    kind: DatasetKind,
    service: DatasetService = Depends(get_dataset_service),
) -> DatasetPreview:
    result = service.preview(kind)
    return DatasetPreview(
        kind=result.kind, columns=result.columns, rows=result.rows, total=result.total
    )


@router.delete("/datasets/{kind}", status_code=204)
def clear_dataset(
    kind: DatasetKind,
    service: DatasetService = Depends(get_dataset_service),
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
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )
