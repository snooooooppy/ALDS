"""Independent commercial workbench. Only this service opens the commercial volume."""

import hashlib
import os
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import delivery, master_excel, ocr_jobs, ocr_review
from .batches import (
    MAX_SOURCES,
    Draft,
    Masters,
    database,
    encode,
    latest,
    masters,
    record_file,
    save,
    source,
)
from .catalog import COLUMNS, ORDER, normalize, require
from .comparison import compare
from .exports import export
from .intake import decode, template
from .planning import Options, plan
from .samples import Samples


def create_app(directory: Path | None = None) -> FastAPI:
    server = os.getenv("ALDS_SERVER") == "1"
    root = directory or Path(
        os.getenv(
            "COMMERCIAL_DATA_DIR",
            "/var/lib/commercial" if server else str(Path.home() / ".local/share/alds-commercial"),
        )
    )
    path = root / "commercial.sqlite3"
    app = FastAPI(title="ALDS 商业化物流", openapi_url=None if server else "/openapi.json")
    token = secrets.token_urlsafe(32)

    samples = Samples()
    ocr_jobs.install(app, path)

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        key = request.query_params.get("sample_id")
        try:
            sample = samples.lookup(key)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, exc.status_code)
        request.state.path = sample.path if sample else path
        request.state.token = hashlib.sha256((token + key).encode()).hexdigest() if key else token
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if (
                origin and origin != f"http://{request.headers.get('host')}"
            ) or not secrets.compare_digest(
                request.headers.get("X-Commercial-Token", ""), request.state.token
            ):
                return JSONResponse({"detail": "请刷新工作台后重试"}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "commercial"}

    @app.post("/api/v1/sample")
    def load_sample(sample_id: str | None = None) -> dict:
        return dict(id=samples.create(sample_id))

    @app.post("/api/v1/sample/exit")
    def exit_sample(sample_id: str) -> dict:
        samples.discard(sample_id)
        return {"ok": True}

    @app.get("/api/v1/workspace")
    def workspace(request: Request) -> dict:
        with database(request.state.path) as db:
            batches = [
                dict(r)
                for r in db.execute(
                    "SELECT id,revision,name,day,period,confirmed,created FROM history "
                    "ORDER BY rowid DESC"
                )
            ]
            return dict(
                token=request.state.token,
                **({"ocr_review": True} if ocr_review.enabled(request) else {}),
                columns=COLUMNS,
                fields=ORDER,
                max_sources=MAX_SOURCES,
                masters=masters(db),
                history=batches,
            )

    @app.put("/api/v1/masters")
    def update(request: Request, value: Masters) -> Masters:
        tables = normalize(value.tables)
        with database(request.state.path, True) as db:
            if value.version != masters(db).version:
                raise HTTPException(409, "主数据已更新，请刷新")
            db.execute("INSERT INTO catalog(data) VALUES(?)", (encode(tables),))
            return masters(db)

    @app.get("/api/v1/masters/template")
    def master_template() -> Response:
        filename = quote("商业化物流最小主数据模板.xlsx")
        return Response(
            master_excel.template(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    @app.post("/api/v1/masters/preview")
    def preview_masters(request: Request, version: int, file: UploadFile) -> dict:
        require((file.filename or "").lower().endswith(".xlsx"), "请选择 .xlsx 主数据模板")
        data = file.file.read(master_excel.MAX_BYTES + 1)
        require(0 < len(data) <= master_excel.MAX_BYTES, "请选择 12 MB 以内的非空文件")
        with database(request.state.path) as db:
            current = masters(db)
        if version != current.version:
            raise HTTPException(409, "主数据已更新，请刷新")
        return master_excel.preview(data, current)

    @app.get("/api/v1/template")
    def download(sample: bool = False) -> Response:
        return Response(
            template(sample),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="commercial-orders.xlsx"'},
        )

    @app.post("/api/v1/sources")
    def upload(request: Request, file: UploadFile) -> dict:
        data = file.file.read(12 * 1024**2 + 1)
        require(0 < len(data) <= 12 * 1024**2, "请选择 12 MB 以内的非空文件")
        name = Path(file.filename or "").name
        if ocr_review.enabled(request) and name.lower().endswith(".pdf"):
            raise HTTPException(422, "请通过识别复核流程导入 PDF")
        rows = decode(name, data)
        with database(request.state.path, True) as db:
            return record_file(db, name, data, rows)

    @app.get("/api/v1/sources/{sid}")
    def original(request: Request, sid: str) -> Response:
        with database(request.state.path) as db:
            record = source(db, sid)
            return Response(
                record["data"],
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": "attachment; filename*=UTF-8''"
                    + quote(record["name"], safe="")
                },
            )

    @app.post("/api/v1/batches")
    def persist(
        request: Request, draft: Draft, key: str | None = None, confirm: bool = False
    ) -> dict:
        with (
            ocr_review.guard(
                request, draft.sources, draft.lines, draft.catalog_version
            ) as originals,
            database(request.state.path, True) as db,
        ):
            return save(db, draft, key, confirm, originals)

    @app.get("/api/v1/batches/{key}")
    def reopen(request: Request, key: str, revision: int | None = None) -> dict:
        with database(request.state.path) as db:
            return latest(db, key, revision)

    @app.post("/api/v1/batches/{key}/trucks")
    def trucks(request: Request, key: str, options: Options) -> dict:
        with database(request.state.path) as db:
            batch = latest(db, key)
        return plan(batch, options)

    @app.post("/api/v1/batches/{key}/compare")
    def compare_batch(request: Request, key: str, options: Options) -> dict:
        with database(request.state.path) as db:
            batch = latest(db, key)
        return compare(batch, options)

    @app.get("/api/v1/batches/{key}/plans")
    def plans(request: Request, key: str) -> list[dict]:
        with database(request.state.path) as db:
            return delivery.revisions(db, key)

    @app.post("/api/v1/batches/{key}/plans/preview")
    def adjust(request: Request, key: str, config: delivery.Adjustment) -> dict:
        return delivery.preview(request.state.path, key, config)

    @app.post("/api/v1/batches/{key}/plans")
    def store_plan(request: Request, key: str, value: delivery.SavePlan) -> dict:
        return delivery.persist(request.state.path, key, value)

    @app.get("/api/v1/batches/{key}/plans/{version}")
    def get_plan(request: Request, key: str, version: int) -> dict:
        with database(request.state.path) as db:
            return delivery.read_plan(db, key, version)

    @app.get("/api/v1/batches/{key}/plans/{version}/xlsx")
    def download_plan(
        request: Request, key: str, version: int, carrier: str | None = None
    ) -> Response:
        data = get_plan(request, key, version)
        filename = (
            "内部原单核对表" if carrier is None else "供应商发运表-" + carrier
        ) + f"-V{version}.xlsx"
        return Response(
            export(data, carrier),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe="")
            },
        )

    if server:
        app.mount(
            "/commercial",
            StaticFiles(
                directory=Path(__file__).resolve().parents[5] / "web/dist/commercial", html=True
            ),
        )
    return app
