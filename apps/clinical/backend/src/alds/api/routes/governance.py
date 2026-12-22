"""Explicit preview before a single-table publication. No client-supplied replacement rows."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from alds.adapters.persistence.collaboration import Row, encode, write_context
from alds.api.dependencies import get_maintenance_service
from alds.api.routes.batches import personal
from alds.api.schemas.simulations import CalculationSettings
from alds.application import master_center as center
from alds.application.datasets import DatasetService
from alds.domain import master
from alds.ops.governance import Governance
from alds.shared.errors import AppError

router = APIRouter(prefix="/governance")
Kind = Literal["pv", "geo", "quotes", "cap", "zones", "settings"]


class Change(BaseModel):
    revision: str
    action: Literal["disable", "enable", "restore"]
    target: str = Field(min_length=1, max_length=2048)
    preview: str | None = None


@router.get("")
def status(request: Request) -> Row:
    user = request.state.user
    if not user:
        raise AppError("PERSONAL_ONLY", "仅个人账号可用", 403)
    return dict(request.app.state.governance.status(user.user_id, user.admin))


@router.post("/plans/{sid}/{action}")
def change_plan(
    request: Request,
    sid: str,
    action: Literal["end", "reopen", "purge"],
    discard_stale_drafts: bool = False,
) -> dict[str, bool]:
    owner = personal().owner
    request.app.state.governance.change_plan(
        owner, sid, action, discard_stale_drafts=discard_stale_drafts
    )
    return {"ok": True}


def entries(kind: str, rows: list[Row]) -> dict[str, Row]:
    return {
        ("settings" if kind == "settings" else encode(master.business_key(kind, r))): r
        for r in rows
    }


def tables(service: DatasetService) -> tuple[str, dict[str, list[Row]]]:
    repo = service.repository
    rev, snapshots, _, zones, settings = repo.center_state()
    current = {k: list(snapshots[k].rows) if k in snapshots else [] for k in master.FIELDS}
    current["zones"] = zones
    current["settings"] = [
        CalculationSettings.model_validate(settings).model_dump(mode="json", exclude={"strategy"})
    ]
    return rev, current


@router.get("/master/{kind}")
def history(
    request: Request, kind: Kind, service: DatasetService = Depends(get_maintenance_service)
) -> Row:
    personal()
    store: Governance = request.app.state.governance
    revision, data = tables(service)
    active = entries(kind, data[kind])
    with store.connect() as db:
        parked = {
            r[0]: json.loads(r[1])
            for r in db.execute(
                "SELECT identity,payload FROM disabled_master WHERE kind=?", (kind,)
            )
        }
        versions = [
            dict(r)
            for r in db.execute(
                """SELECT s.id,s.created,a.username,s.source
            FROM master_snapshot s LEFT JOIN clinical_account a ON s.actor=a.id
            WHERE s.id!=? AND (s.previous IS NULL OR EXISTS(
             SELECT 1 FROM master_change m WHERE m.snapshot=s.id AND m.kind=?)
             OR s.id=(SELECT previous FROM master_snapshot WHERE id=?))
            ORDER BY s.rowid DESC""",
                (revision, kind, revision),
            )
        ]
    return dict(revision=revision, versions=versions, active=active, disabled=parked)


def references(data: dict[str, list[Row]], kind: str, before: list[Row]) -> None:
    boxes = {master.business_key("geo", row) for row in data["geo"]}
    if kind == "quotes":
        old = {master.business_key("quotes", row) for row in before}
        for quote in data["quotes"]:
            if master.business_key("quotes", quote) not in old:
                center.check(
                    master.business_key("geo", quote) in boxes, "历史报价缺少关联箱型，请先恢复箱型"
                )
    if kind in ("geo", "pv", "cap"):
        saps = {r["sap_code"] for r in data["pv"]}
        pairs = {b[:2] for b in boxes}
        prior = {master.business_key(kind, row) for row in before}
        prior_boxes = {key[:2] for key in prior}
        for cap in data["cap"]:
            sap = cap["sap_code"]
            box = cap["supplier_id"], cap["box_id"]
            if kind == "cap" and master.business_key(kind, cap) in prior:
                continue
            lost_product = sap not in saps and (kind == "cap" or (kind == "pv" and (sap,) in prior))
            lost_box = box not in pairs and (
                kind == "cap" or (kind == "geo" and box in prior_boxes)
            )
            center.check(
                not lost_product and not lost_box,
                "装箱限制引用的产品或箱型缺失，请先核对装箱限制",
            )


@router.post("/master/{kind}/{step}")
def publish(
    request: Request,
    kind: Kind,
    step: Literal["preview", "publish"],
    body: Change,
    service: DatasetService = Depends(get_maintenance_service),
) -> Row:
    write = personal()
    repo = service.repository
    store: Governance = request.app.state.governance
    revision, data = tables(service)
    if body.revision != revision:
        raise AppError("STALE_DATA", "主数据已更新，请刷新后重新预览", 409)
    previous = data[kind]
    old = entries(kind, previous)
    if body.action == "restore":
        snapshots, _, settings = repo.frozen(body.target)
        if kind == "settings":
            data[kind] = [
                CalculationSettings.model_validate(settings).model_dump(
                    mode="json", exclude={"strategy"}
                )
            ]
        elif kind == "zones":
            with store.connect() as db:
                data[kind] = json.loads(
                    db.execute(
                        "SELECT zones FROM master_snapshot WHERE id=?", (body.target,)
                    ).fetchone()[0]
                )
        else:
            data[kind] = list(snapshots[kind].rows) if kind in snapshots else []
    else:
        if kind in ("zones", "settings"):
            raise AppError("INVALID_MASTER", "温区请在表格中启用或停用", 422)
        if body.action == "disable":
            center.check(body.target in old, "找不到所选记录")
            data[kind] = [row for identity, row in old.items() if identity != body.target]
        else:
            with store.connect() as db:
                row = db.execute(
                    "SELECT payload FROM disabled_master WHERE kind=? AND identity=?",
                    (kind, body.target),
                ).fetchone()
            if not row or body.target in old:
                raise AppError("STALE_DATA", "记录已变化，请重新核对", 409)
            data[kind] = [*previous, json.loads(row[0])]
    new = entries(kind, data[kind])
    diff = [
        dict(identity=k, before=old.get(k), after=new.get(k))
        for k in sorted(old.keys() | new.keys())
        if old.get(k) != new.get(k)
    ]
    token = hashlib.sha256(
        encode([revision, kind, body.action, body.target, diff]).encode()
    ).hexdigest()
    if step == "publish" and token != body.preview:
        raise AppError("PREVIEW_REQUIRED", "请先核对本次变更明细", 409)
    write_context.set(
        replace(
            write,
            master=revision,
            source=body.action
            + " "
            + kind
            + " "
            + (body.target if body.action == "restore" else ""),
        )
    )
    preview = step == "preview"
    changed = False
    try:
        references(data, kind, previous)
        if kind == "cap":
            limits = master.normalized_limits(data["cap"])
            if not preview and diff:
                changed = repo.save_center(
                    revision, {"cap": limits}, [], False, audit_source=body.action
                )
        else:
            changed = center.save(
                repo,
                revision,
                None if kind == "settings" else {k: data[k] for k in center.COLUMNS},
                [],
                False,
                data["settings"][0] if kind == "settings" else None,
                audit_source=body.action,
                validate_only=preview or not diff,
                only=kind,
            )
    except AppError as error:
        if preview and error.status_code == 422:
            return dict(changes=diff, blocked=error.message)
        raise
    if changed:
        service.invalidate()
    return dict(changes=diff, preview=token, revision=repo.revision())
