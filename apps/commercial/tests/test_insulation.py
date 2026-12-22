from collections import Counter

import pytest

from commercial.catalog import review
from commercial.comparison import compare
from commercial.planning import Options, plan
from commercial.samples import catalog

OPT = Options(zone="2~8℃", pallet="P01")


def frozen(*counts):
    tables = catalog()
    line = dict(
        Site="A",
        原单号="F01",
        批号="LOT1",
        物料编码="DEMO-02",
        客户="示例客户甲",
        完整地址="苏州市示例路1号",
        单位="箱",
    )
    lines = review([dict(line, 数量=str(n)) for n in counts], tables)
    assert all(not r["问题"] for r in lines)
    return dict(confirmed=True, catalog=tables, lines=lines)


def packages(t):
    return [u for pallet in t["placements"] for u in pallet["placements"] if u["placements"]]


@pytest.mark.parametrize("counts", [(4,), (2, 2), (1, 2, 1), (1, 1, 1, 1)])
def test_repartition_keeps_fees_and_source_cartons(counts):
    b = frozen(*counts)
    result = compare(b, OPT)
    truck = result["truck"]
    assert truck["total"] == "875.00"
    (t,) = truck["trips"]
    assert t["boxes"] == {"T01": 1} and t["fee"] == "25.00"
    (box,) = packages(t)
    assert box["weight_g"] == 9000
    assert [(u["line"], u["instance_id"]) for u in box["placements"]] == [
        (i, f"L{i}-{j + 1}") for i, n in enumerate(counts, 1) for j in range(n)
    ]
    assert result["box"]["total"] == compare(frozen(4), OPT)["box"]["total"]
    assert sum(len(x["placements"]) for x in result["box"]["orders"][0]["boxes"]) == 40


@pytest.mark.parametrize(
    "field,value",
    [("Site", "B"), ("原单号", "F02"), ("批号", "LOT2"), ("物料编码", "F03"), ("温区", "低温")],
)
def test_separate_groups_even_on_mixed_pallet(field, value):
    b = frozen(1, 1)
    b["lines"][1][field] = value
    c = b["catalog"]
    if field == "物料编码":
        c["产品"].append(dict(c["产品"][1], 物料编码=value))
    if field == "温区":
        c["温控箱"].append(dict(c["温控箱"][0], 箱型="T03", 温区=value))
    (t,) = plan(b, OPT)["trips"]
    assert t["fee"] == "50.00"
    assert sorted([u["line"] for u in box["placements"]] for box in packages(t)) == [[1], [2]]


def test_non_adjacent_rows_and_missing_lot():
    b = frozen(1, 1, 1)
    b["lines"][1]["批号"] = "OTHER"
    (t,) = plan(b, OPT.model_copy(update={"mix": False}))["trips"]
    assert sorted([u["line"] for u in box["placements"]] for box in packages(t)) == [[1, 3], [2]]
    for r in b["lines"]:
        del r["批号"]
    assert plan(b, OPT)["trips"][0]["boxes"] == {"T01": 3}


def test_group_capacity_and_weight():
    b = frozen(1, 2, 1)
    b["catalog"]["温控箱"][0]["载重g"] = "2000"
    (t,) = plan(b, OPT)["trips"]
    assert t["boxes"] == {"T01": 2} and t["fee"] == "50.00"
    assert [box["weight_g"] for box in packages(t)] == [7000, 7000]
    assert Counter(u["line"] for box in packages(t) for u in box["placements"]) == {
        1: 1,
        2: 2,
        3: 1,
    }


def test_combined_box_never_exceeds_pallet_payload():
    # One 5 kg empty container + 4 kg would exceed the 7 kg pallet rating.
    b = frozen(2, 2)
    b["catalog"]["托盘"][0]["载重g"] = "7000"
    (t,) = plan(b, OPT)["trips"]
    assert len(t["placements"]) == 2
    assert [box["weight_g"] for box in packages(t)] == [7000, 7000]
    assert t["fee"] == "50.00"


def test_combined_cartons_select_cheapest_feasible_spec():
    b = frozen(1, 1, 1, 1)
    boxes = b["catalog"]["温控箱"]
    boxes.append(dict(boxes[0], 箱型="SMALL", 载重g="1000", 随车单价元="9.00"))
    (t,) = plan(b, OPT)["trips"]
    assert t["boxes"] == {"T01": 1}
    assert t["fee"] == "25.00"


def test_direct_cartons_are_not_repacked_or_lost():
    b = frozen(2, 1, 2)
    b["lines"][1].update(物料编码="DEMO-01", 温区=OPT.zone)
    (t,) = plan(b, OPT)["trips"]
    assert t["boxes"] == {"T01": 1}
    assert [
        u["instance_id"] for p in t["placements"] for u in p["placements"] if not u["placements"]
    ] == ["L2-1"]
    assert [u["line"] for u in packages(t)[0]["placements"]] == [1, 1, 3, 3]
