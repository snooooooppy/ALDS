"""Revision-bound quote pages. Row numbers are stable within one master revision."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from alds.application.master_center import COLUMNS, Row, Tables, check

PAGE_SIZE = 20


class QuoteChanges(BaseModel):
    edits: dict[str, Row | None] = Field(default_factory=dict)
    added: list[Row] = Field(default_factory=list)

    def apply(self, rows: list[Row]) -> list[Row]:
        result = [clean(row) for row in self.added]
        for key in self.edits:
            check(
                key.startswith("quotes")
                and key[6:].isdecimal()
                and len(key) < 16
                and int(key[6:]) < len(rows)
                and key == f"quotes{int(key[6:])}",
                "报价行号无效",
            )
        for i, row in enumerate(rows):
            change = self.edits.get(f"quotes{i}", row)
            if change is not None:
                result.append(row if change is row else clean(change))
        return result


def clean(row: Row) -> Row:
    return {k: row.get(k, "") for k in COLUMNS["quotes"]}


class Sort(BaseModel):
    key: str
    direction: Literal["ascend", "descend"]


class QuotePage(BaseModel):
    revision: str
    page: int = Field(ge=0, default=0)
    search: str = ""
    supplier: str = ""
    zone: str = ""
    state: str = ""
    filters: dict[str, list[str]] = Field(default_factory=dict)
    sort: Sort | None = None
    changes: QuoteChanges = Field(default_factory=QuoteChanges)
    geo: list[Row] | None = None
    errors: list[str] = Field(default_factory=list)
    all_selected: bool = False
    keep_positions: bool = False
    page_size: int = Field(default=PAGE_SIZE, ge=1, le=100)


def pending(row: Row, boxes: dict[tuple[str, ...], Row]) -> str:
    reasons = []
    if not positive(row.get("duration_hours", "")):
        reasons.append("待补时效")
    box = boxes.get(box_key(row))
    if not box:
        reasons.append("待补箱型")
    elif box.get("enabled") == "0":
        reasons.append("箱型已停用")
    elif not all(positive(box.get(k, "")) for k in ("inner_l_mm", "inner_w_mm", "inner_h_mm")):
        reasons.append("箱型待补尺寸")
    return "，".join(reasons)


def positive(value: str) -> bool:
    try:
        return float(value) > 0
    except ValueError:
        return False


def box_key(row: Row) -> tuple[str, ...]:
    return tuple(row.get(k, "").strip() for k in ("supplier_id", "box_id", "temperature"))


def compact(value: str) -> str:
    return "".join(value.lower().split())


def page(data: Tables, q: QuotePage) -> dict[str, Any]:
    original = data["quotes"]
    changes = q.changes
    boxes = {box_key(b): b for b in (data["geo"] if q.geo is None else q.geo)}
    fields = [*COLUMNS["quotes"], "status"]
    choices: dict[str, set[str]] = {k: set() for k in fields}
    filters = {k: set(v) for k, v in q.filters.items() if v}
    search = compact(q.search)
    errors = set(q.errors)
    matches: list[tuple[str, int, str]] = []
    blocked = 0
    count = 0
    check(
        all(r.get("id") and not r["id"].startswith("quotes") for r in changes.added), "新增行号无效"
    )
    rows = [(r["id"], r) for r in changes.added]
    rows.extend((f"quotes{i}", r) for i, r in enumerate(original))
    for rid, raw in rows:
        row = changes.edits.get(rid, raw)
        if row is None:
            continue
        if q.keep_positions and rid.startswith("quotes") and q.state != "errors":
            row = raw
        reason = pending(row, boxes)
        blocked += bool(reason)
        if (
            q.supplier
            and row.get("supplier_id") != q.supplier
            or q.zone
            and row.get("temperature") != q.zone
            or q.state == "blocked"
            and not reason
            or q.state == "errors"
            and rid not in errors
            or search
            and search not in compact("".join(row.get(k, "") for k in COLUMNS["quotes"]))
        ):
            continue
        count += 1
        values = {k: row.get(k, "").strip() for k in COLUMNS["quotes"]}
        values.update(status="待修正" if rid in errors else reason or "可用", index=str(count))
        for k in fields:
            choices[k].add(values[k])
        if all(values.get(k) in allowed for k, allowed in filters.items()):
            matches.append((rid, count, values.get(q.sort.key, "") if q.sort else ""))
    if q.sort:
        numeric = q.sort.key in ("unit_price", "duration_hours", "index")

        def order(item: tuple[str, int, str]) -> tuple[int, float | str]:
            if numeric:
                try:
                    return (0, float(item[2]))
                except ValueError:
                    pass
            return (1, item[2].lower())

        matches.sort(key=order, reverse=q.sort.direction == "descend")
        matches.sort(key=lambda item: not item[2])
    current = min(q.page, max(0, (len(matches) - 1) // q.page_size))
    start = current * q.page_size
    visible = matches if q.all_selected else matches[start : start + q.page_size]
    return dict(
        page=current,
        total=len(matches),
        count=count,
        blocked=blocked,
        choices=choices,
        indices={rid: n for rid, n, _ in visible},
        rows=[
            dict(original[int(rid[6:])], id=rid)
            for rid, _, _ in visible
            if rid.startswith("quotes")
        ],
    )


def slice_published(rows: list[Row], metadata: dict[str, Any], number: int) -> dict[str, Any]:
    current = min(number, max(0, (len(rows) - 1) // PAGE_SIZE))
    start = current * PAGE_SIZE
    visible = [
        dict(r, id=f"quotes{i}") for i, r in enumerate(rows[start : start + PAGE_SIZE], start)
    ]
    return dict(
        metadata,
        page=current,
        rows=visible,
        indices={r["id"]: i for i, r in enumerate(visible, start + 1)},
    )
