"""初始化快照必须能从原始 Excel 复现，且不虚构缺失的业务数据。"""

import csv
from collections import Counter
from pathlib import Path
from runpy import run_path

import pytest

from alds.application.initial_data import _read_initial_datasets
from alds.domain.master import FIELDS, TEMPERATURES, business_key

BUILDER = Path(__file__).resolve().parents[2] / "scripts/build_initial_data.py"


def test_seed_and_review_list_match_source_workbooks() -> None:
    for path, expected in run_path(str(BUILDER))["build"]().items():
        assert path.read_text(encoding="utf-8") == expected, path


def test_review_list_points_to_excel_rows_and_flags_disjoint_ranges() -> None:
    path = run_path(str(BUILDER))["REPORT"]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    references = {r["涉及对象"]: r["源 Excel 行号"] for r in rows}
    assert references["IM04-IBI3036001"] == "233–234"
    assert references["中集冷云 / 苏州 / 伊犁哈萨克自治州"] == "387–411"
    assert not any(r["来源文件"] == "箱型规格主数据(1).xlsx" for r in rows)
    assert next(v for k, v in references.items() if k.startswith("CN04-375003 /")) == "96"
    pending = [r for r in rows if r["核对项"] == "缺关联箱型"]
    assert sum(int(r["涉及原始行数（可重叠）"]) for r in pending) == 3050
    assert all("非连续" in r["源 Excel 行号"] for r in pending)


def test_seed_keeps_unique_business_keys_and_pending_rows() -> None:
    datasets = _read_initial_datasets()
    assert tuple(datasets) == ("geo", "pv", "quotes")
    assert {kind: len(rows) for kind, (_, rows) in datasets.items()} == {
        "geo": 15,
        "pv": 232,
        "quotes": 5345,
    }
    for kind, (_, rows) in datasets.items():
        assert len({business_key(kind, row) for row in rows}) == len(rows)
        assert all(row["temperature"] in TEMPERATURES for row in rows)
        assert all(tuple(row) == tuple(FIELDS[kind]) for row in rows)

    products = {row["sap_code"]: row for row in datasets["pv"][1]}
    dims = ("length_mm", "width_mm", "height_mm")
    assert sum(all(row[k] == "0" for k in dims) for row in products.values()) == 23
    assert tuple(products["IM04-IBI3036001"][k] for k in dims) == ("145", "78", "25")
    assert products["CN03-IBI3016001"]["temperature"] == "-25至-15℃"

    boxes = datasets["geo"][1]
    assert tuple(FIELDS["geo"]) == (
        "supplier_id",
        "box_id",
        "inner_l_mm",
        "inner_w_mm",
        "inner_h_mm",
        "temperature",
    )
    assert {row["box_id"] for row in boxes} == {"28L", "56L", "70L", "97L", "130L"}
    specs = {business_key("geo", row) for row in boxes}
    quotes = datasets["quotes"][1]
    assert all(row["supplier_id"] == "中集冷云" and row["origin_city"] == "苏州" for row in quotes)
    assert quotes[0]["dest_city"] == "上海"
    assert sum(business_key("geo", row) not in specs for row in quotes) == 3050
    missing = Counter(row["dest_city"] for row in quotes if row["duration_hours"] == "")
    assert missing == {"伊犁哈萨克自治州": 25}
    precise = [row for row in quotes if len(row["unit_price"].partition(".")[2]) == 3]
    assert len(precise) == 293
    assert all(row["temperature"] == "干冰" for row in precise)
    assert any(row["unit_price"] == "624.575" for row in precise)


def test_duplicate_product_cannot_overwrite_or_mix_conflicting_dimensions() -> None:
    merge = run_path(str(BUILDER))["_merge"]
    partial = {"sap_code": "A", "length_mm": "10", "width_mm": ""}
    complete = dict(partial, width_mm="15")
    assert merge("pv", partial, complete) == merge("pv", complete, partial) == complete
    with pytest.raises(ValueError, match="冲突"):
        merge("pv", complete, dict(complete, length_mm="11"))
    with pytest.raises(ValueError, match="冲突"):
        merge("pv", partial, dict(complete, length_mm=""))


def test_six_column_geo_upgrade_keeps_local_edits_and_runs_once(tmp_path: Path) -> None:
    from alds.adapters.persistence.db import Database
    from alds.adapters.persistence.models import SchemaMeta
    from alds.adapters.persistence.repositories import DatasetRepository
    from alds.application.initial_data import load_initial_master_data

    db = Database(tmp_path / "alds.db", tmp_path / "backups")
    db.initialize()
    try:
        repo = DatasetRepository(db.session_factory)
        load_initial_master_data(repo)
        pv, quotes = repo.latest("pv"), repo.latest("quotes")
        row = dict(_read_initial_datasets()["geo"][1][0], inner_l_mm="306")
        prior = dict(row, retired_column="48")
        version = repo.save("geo", "在线维护", tuple(prior), [prior]).version
        with db.session_factory.begin() as session:
            session.merge(SchemaMeta(key="master_data_initialized", value="3"))

        load_initial_master_data(repo)
        current = repo.latest("geo")
        assert current and current.version == version + 1
        assert current.rows == (row,)
        assert current.columns == tuple(FIELDS["geo"])
        assert repo.latest("pv") == pv and repo.latest("quotes") == quotes
        load_initial_master_data(repo)
        assert repo.latest("geo") == current
    finally:
        db.close()
