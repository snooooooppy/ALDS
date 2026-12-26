"""当次订单的最小包装尺寸。只在用户另行确认后写入物料主数据。"""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from alds.adapters.persistence.repositories import DatasetRepository, DatasetSnapshot
from alds.application import master_center
from alds.application.master_data import has_dimensions
from alds.application.orders import OrderSession
from alds.domain import master
from alds.shared.errors import AppError

Row = dict[str, str]
Sizes = dict[str, Row]
AXES = ("length_mm", "width_mm", "height_mm")


def _index(rows: list[Row]) -> dict[str, list[int]]:
    lines: dict[str, list[int]] = defaultdict(list)
    for i, row in enumerate(rows):
        lines[row["drug_sap"].strip()].append(i)
    return lines


def dimension_items(
    rows: list[Row], temporary: Sizes, products: Sequence[Row]
) -> list[dict[str, Any]]:
    by_code = {p["sap_code"]: p for p in products}
    items = []
    for sap, indexes in _index(rows).items():
        product = by_code.get(sap, {})
        if not sap or len(sap) > 128 or has_dimensions(product):
            continue
        units = {rows[i]["unit"].strip() for i in indexes}
        tickets = {
            tuple(rows[i][k].strip() for k in ("plan_id", "center_id", "center_sap"))
            for i in indexes
        }
        override = temporary.get(sap)
        sizes = override or product
        items.append(
            dict(
                sap_code=sap,
                name=product.get("name") or rows[indexes[0]]["drug_name"],
                temperature=product.get("temperature", ""),
                unit="、".join(sorted(units)),
                conflict=len(units) != 1 or "" in units,
                line_numbers=[i + 1 for i in indexes],
                ticket_count=len(tickets),
                known=bool(product),
                temporary=bool(override),
                **{k: sizes.get(k, "") for k in AXES},
            )
        )
    return items


def apply_sizes(products: list[Row], orders: list[Row], temporary: Sizes) -> list[dict[str, Any]]:
    """Patch only a calculation copy. A now-complete master always wins."""
    if not temporary:
        return []
    by_code = {r["sap_code"]: r for r in products}
    trace: list[dict[str, Any]] = []
    for sap, indexes in _index(orders).items():
        entry = temporary.get(sap)
        if not entry or any(orders[i]["unit"].strip() != entry["unit"] for i in indexes):
            continue
        product = by_code.get(sap)
        if product is not None and has_dimensions(product):
            continue
        dims = {k: entry[k] for k in AXES}
        if product is None:
            products.append({"sap_code": sap, **dims})
        else:
            product.update(dims)
        for i in indexes:
            oid = "|".join(orders[i][k].strip() for k in ("plan_id", "center_id", "center_sap"))
            trace.append(dict(row=i + 1, order_id=oid, sap_code=sap, unit=entry["unit"], **dims))
    return sorted(trace, key=lambda r: r["row"])


def product_version(snapshot: DatasetSnapshot | None) -> int:
    return snapshot.version if snapshot else 0


def update_dimensions(
    session: OrderSession,
    repo: DatasetRepository,
    *,
    revision: int,
    product_version_expected: int,
    sap_code: str,
    action: str,
    dimensions: Row | None,
    name: str,
    temperature: str,
    sample: bool,
) -> None:
    def resolve(orders: list[Row], previous: Row | None) -> Row | None:
        snapshot = repo.latest("pv")
        if product_version(snapshot) != product_version_expected:
            raise AppError("STALE_DATA", "产品主数据已变化，请刷新后重新核对", 409)
        lines = [r for r in orders if r["drug_sap"].strip() == sap_code]
        if not lines:
            raise AppError("UNKNOWN_PRODUCT", "本批订单中没有该物料", 422)
        if action == "clear":
            if not previous:
                raise AppError("MISSING_SIZE", "该物料没有临时尺寸", 422)
            return None
        units = {r["unit"].strip() for r in lines}
        if len(units) != 1 or not all(units):
            raise AppError("UNIT_CONFLICT", "请先统一该物料在本批订单中的最小包装单位", 422)
        product = (
            next((r for r in snapshot.rows if r["sap_code"] == sap_code), None)
            if snapshot
            else None
        )
        if product and has_dimensions(product):
            raise AppError("SIZE_EXISTS", "产品已有完整尺寸，请在产品主数据中维护", 422)
        if action == "temporary":
            if not dimensions:
                raise AppError("MISSING_SIZE", "请填写最小包装长、宽、高", 422)
            return {"unit": lines[0]["unit"].strip(), **master.validated_dimensions(dimensions)}
        if action != "publish" or not previous or dimensions is not None:
            raise AppError("MISSING_SIZE", "请先保存临时尺寸，核对后单独确认写入", 422)
        # Reload the full revision under the order lock and let the master transaction
        # recheck it when writing. Never publish changed values from a stale dialog.
        current, snapshots, _, zones, _ = repo.center_state()
        if product_version(snapshots.get("pv")) != product_version_expected:
            raise AppError("STALE_DATA", "产品主数据已变化，请刷新后重新核对", 409)
        data = {k: master_center.records(snapshots, k) for k in master.CORE}
        data["zones"] = zones
        target = next((r for r in data["pv"] if r["sap_code"] == sap_code), None)
        if target is None:
            if not name or not temperature:
                raise AppError(
                    "MISSING_PRODUCT_FIELDS", "新物料入库前请确认名称和默认存储温区", 422
                )
            target = {"sap_code": sap_code, "name": name, "temperature": temperature}
            data["pv"].append(target)
        target.update({k: previous[k] for k in AXES})
        master_center.save(
            repo,
            current,
            data,
            orders,
            sample,
            source="订单尺寸补录",
            audit_source="order_dimensions",
        )
        return None

    session.change_dimensions(revision, sap_code, resolve, published=action == "publish")
