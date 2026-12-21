"""Independent commercial workbench. Only this service opens the commercial volume."""

import hashlib
import json
import os
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .batches import Draft, Masters, database, encode, latest, masters, save, source
from .catalog import COLUMNS, ORDER, normalize, require
from .intake import decode, template
from .planning import Options, plan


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

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if (
                origin and origin != f"http://{request.headers.get('host')}"
            ) or not secrets.compare_digest(request.headers.get("X-Commercial-Token", ""), token):
                return JSONResponse({"detail": "请刷新工作台后重试"}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "commercial"}

    @app.get("/api/v1/workspace")
    def workspace() -> dict:
        with database(path) as db:
            batches = [
                dict(r)
                for r in db.execute(
                    "SELECT id,revision,name,day,period,confirmed,created FROM history "
                    "ORDER BY rowid DESC"
                )
            ]
            return dict(
                token=token, columns=COLUMNS, fields=ORDER, masters=masters(db), history=batches
            )

    @app.put("/api/v1/masters")
    def update(value: Masters) -> Masters:
        tables = normalize(value.tables)
        with database(path, True) as db:
            if value.version != masters(db).version:
                raise HTTPException(409, "主数据已更新，请刷新")
            db.execute("INSERT INTO catalog(data) VALUES(?)", (encode(tables),))
            return masters(db)

    @app.get("/api/v1/template")
    def download(sample: bool = False) -> Response:
        return Response(
            template(sample),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="commercial-orders.xlsx"'},
        )

    @app.post("/api/v1/sources")
    def upload(file: UploadFile) -> dict:
        data = file.file.read(12 * 1024**2 + 1)
        require(0 < len(data) <= 12 * 1024**2, "请选择 12 MB 以内的非空文件")
        name = Path(file.filename or "").name
        sid = hashlib.sha256(data).hexdigest()
        rows = decode(name, data)
        with database(path, True) as db:
            db.execute(
                "INSERT OR IGNORE INTO sources VALUES(?,?,?,?)", (sid, name, data, encode(rows))
            )
            record = source(db, sid)
            return dict(
                id=sid,
                lines=[
                    {**row, "ref": f"{sid}:{i}", "文件": record["name"]}
                    for i, row in enumerate(json.loads(record["raw"]))
                ],
            )

    @app.get("/api/v1/sources/{sid}")
    def original(sid: str) -> Response:
        with database(path) as db:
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
    def persist(draft: Draft, key: str | None = None, confirm: bool = False) -> dict:
        with database(path, True) as db:
            return save(db, draft, key, confirm)

    @app.get("/api/v1/batches/{key}")
    def reopen(key: str, revision: int | None = None) -> dict:
        with database(path) as db:
            return latest(db, key, revision)

    @app.post("/api/v1/batches/{key}/trucks")
    def trucks(key: str, options: Options) -> dict:
        with database(path) as db:
            batch = latest(db, key)
        return plan(batch, options)

    if server:
        app.mount(
            "/commercial",
            StaticFiles(
                directory=Path(__file__).resolve().parents[5] / "web/dist/commercial", html=True
            ),
        )
    return app
