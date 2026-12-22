"""Isolated sample workspaces, seeded through the normal import and batch checks."""

import secrets
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

from fastapi import HTTPException

from alds_spreadsheet.writer import build_workbook

from .batches import Draft, database, encode, record_file, save
from .catalog import ORDER, Catalog, examples, normalize
from .intake import decode


def catalog() -> Catalog:
    c = examples()
    c["产品"][0].update(长mm="600", 宽mm="500", 最大层数="2")
    c["产品"].append(
        dict(
            c["产品"][0],
            物料编码="DEMO-02",
            品名="示例冻品",
            温区="冷冻",
            长mm="200",
            宽mm="150",
            毛重g="1000",
        )
    )
    c["温控箱"][0].update(温区="冷冻", 适用车温区="2~8℃", 随车占位="单层上托", 随车单价元="25.00")
    for i, name in enumerate("丙丁", 3):
        c["收货点"].append(
            dict(
                c["收货点"][0],
                收货点=f"S0{i}",
                客户="示例客户" + name,
                完整地址=f"苏州市示例路{i}号",
            )
        )
    c["车辆"][0].update(内长mm="7200", 托位="12")
    c["供应商"].append(dict(供应商="C02", 名称="示例承运商乙", 默认省份=""))
    q = c["报价"][0]
    c["报价"] = []
    for carrier, prices in [("C01", [1000, 900, 970]), ("C02", [1100, 850, 990])]:
        for cities, price in zip(["苏州,南京", "苏州", "南京"], prices, strict=True):
            c["报价"].append(
                dict(
                    q,
                    报价编号=f"Q{len(c['报价']) + 1:02}",
                    城市组合=cities,
                    供应商=carrier,
                    基价元=str(price),
                )
            )
    c["温控箱"].append(
        dict(
            c["温控箱"][0],
            箱型="T02",
            温区="2~8℃",
            内长mm="600",
            内宽mm="500",
            内高mm="500",
            长mm="700",
            宽mm="600",
            高mm="600",
            适用车温区="",
            随车占位="",
            随车单价元="",
        )
    )
    c["产品"][1].update(
        零担装箱方式="拆箱", 每箱内包装数="10", 内长mm="50", 内宽mm="50", 内高mm="60", 内重g="90"
    )
    c["时效"] = []
    for carrier, price in [("C01", 42), ("C02", 38)]:
        for city in ("苏州", "南京"):
            for mode, hours in [("冷链车", 72), ("温控箱", 24)]:
                c["时效"].append(
                    dict(
                        时效编号=f"L{len(c['时效']) + 1}",
                        供应商=carrier,
                        物理仓="示例仓",
                        省份="江苏省",
                        城市=city,
                        方式=mode,
                        时效小时=str(hours),
                    )
                )
            for spec in ("T01", "T02"):
                c["报价"].append(
                    dict(
                        q,
                        报价编号=f"Q{len(c['报价']) + 1:02}",
                        城市组合=city,
                        供应商=carrier,
                        方式="温控箱",
                        规格=spec,
                        基价元=str(price),
                        加点费元="",
                    )
                )
    return normalize(c)


def seed(path: Path) -> None:
    tables = catalog()
    # Site, order number, destination index, product, quantity, unit
    scenarios = [
        ("外箱复核 · 待确认", False, [("A", "401", 1, 1, 4, "箱"), ("B", "402", 2, 1, 164, "盒")]),
        ("整单超限 · 13 托拆单审批", True, [("A", "301", 1, 1, 104, "箱")]),
        (
            "四点分车 · 随车保温",
            True,
            [
                ("A", "201", 1, 1, 8, "箱"),
                ("A", "202", 2, 1, 8, "箱"),
                ("B", "203", 3, 1, 8, "箱"),
                ("B", "204", 4, 2, 4, "箱"),
            ],
        ),
        (
            "跨市拼车 · 三点八托",
            True,
            [
                ("A", "101", 1, 1, 9, "箱"),
                ("A", "102", 1, 1, 7, "箱"),
                ("B", "101", 2, 1, 24, "箱"),
                ("B", "103", 3, 1, 24, "箱"),
            ],
        ),
    ]
    with database(path, True) as db:
        db.execute("UPDATE catalog SET data=? WHERE version=1", (encode(tables),))
        for name, confirmed, items in scenarios:
            rows = [ORDER]
            for site, number, index, sku, count, unit in items:
                stop = tables["收货点"][index - 1]
                rows.append(
                    [
                        site,
                        number,
                        "LOT-" + number,
                        stop["客户"],
                        stop["完整地址"],
                        f"DEMO-0{sku}",
                        str(count),
                        unit,
                    ]
                )
            data = build_workbook(
                [("发运明细", rows, (1, 2, 3, 6))],
                widths={"发运明细": (14, 20, 18, 25, 44, 20, 14, 12)},
            )
            original = record_file(db, name + ".xlsx", data, decode(name + ".xlsx", data))
            lines = [
                dict(r, 核对="是" if confirmed else "", 核对版本="1" if confirmed else "")
                for r in original["lines"]
            ]
            save(
                db,
                Draft(
                    name=name,
                    date=date.today().isoformat(),
                    period="上午",
                    catalog_version=1,
                    sources=[original["id"]],
                    lines=lines,
                ),
                None,
                confirmed,
            )


@dataclass
class Sample:
    folder: TemporaryDirectory[str] = field(
        default_factory=lambda: TemporaryDirectory(prefix="alds-demo-")
    )
    touched: float = field(default_factory=monotonic)

    @property
    def path(self) -> Path:
        return Path(self.folder.name) / "demo.sqlite3"


class Samples:
    def __init__(self) -> None:
        self.items: dict[str, Sample] = {}
        self.lock = Lock()

    def create(self, previous: str | None) -> str:
        sample = Sample()
        seed(sample.path)
        key = secrets.token_hex(16)
        with self.lock:
            self.items[key] = sample
            if previous:
                self.items.pop(previous, None)
        return key

    def lookup(self, key: str | None) -> Sample | None:
        with self.lock:
            now = monotonic()
            for old in [k for k, v in self.items.items() if now - v.touched > 7200]:
                del self.items[old]
            if key is None:
                return None
            if key not in self.items:
                raise HTTPException(410, "示例已过期，请退出后重新载入")
            sample = self.items[key]
            sample.touched = now
            return sample

    def discard(self, key: str) -> None:
        with self.lock:
            self.items.pop(key, None)
