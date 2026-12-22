from alds.domain.costs import summarize_costs


def _ticket(oid, current, amounts, pool, selected="A"):
    return dict(
        order_id=oid,
        selected_supplier=selected,
        proposals=[dict(supplier_id=selected, complete=True, total_amount=current)],
        quotes=[
            dict(supplier_id=s, in_pool=s in pool, amount=amount, reason="" if amount else "无报价")
            for s, amount in amounts.items()
        ],
    )


def test_contract_mean_is_per_ticket_and_pool_excludes_executing_supplier():
    ticket = _ticket(
        "1", "100.00", {"A": "100", "B": "111", "C": "111", "D": "10", "E": "9999"}, "ABC"
    )
    summary = summarize_costs({"comparisons": [ticket]})
    assert (summary.benchmark_mean, summary.benchmark_saving) == ("2066.20", "1966.20")
    assert summary.pool_alternative == "111.00" and summary.pool_difference == "11.00"
    assert summary.orders[0].pool_alternative_suppliers == ["B", "C"]


def test_disjoint_coverage_half_cent_signed_and_missing_differences():
    summary = summarize_costs(
        {
            "comparisons": [
                _ticket(
                    "odd-cent", "135.00", {"A": "130", "B": "129.99", "C": "10", "D": "250"}, "AB"
                ),
                _ticket("out-of-pool", "140.00", {"A": "140", "B": None, "C": "150"}, "AB"),
                _ticket("alone", "1000.00", {"A": "1000", "B": None}, "AB"),
            ]
        }
    )
    assert summary.current == "1275.00"
    assert (summary.benchmark_count, summary.benchmark_mean, summary.benchmark_saving) == (
        2,
        "275.00",
        "0.00",
    )
    assert (summary.pool_count, summary.pool_alternative, summary.pool_difference) == (
        1,
        "129.99",
        "-5.01",
    )
    assert summary.orders[0].benchmark_saving == "-5.00"
    assert summary.orders[1].pool_difference is None
    assert summary.orders[2].benchmark_saving is None


def test_no_other_supplier_is_distinct_from_identical_prices():
    one = _ticket("solo", "100", {"A": "100"}, "A")
    solo = summarize_costs({"comparisons": [one]})
    assert solo.benchmark_saving is solo.pool_difference is None
    tie = _ticket("tie", "100", {"A": "100", "B": "100"}, "AB")
    tied = summarize_costs({"comparisons": [tie]})
    assert tied.pool_difference == tied.benchmark_saving == "0.00"


def test_market_mean_rounds_each_ticket_to_cents_before_summing():
    tickets = [
        _ticket(oid, "100.00", {"A": "100.00", "B": "100.01"}, "AB") for oid in ("first", "second")
    ]
    summary = summarize_costs({"comparisons": tickets})
    assert [o.benchmark_mean for o in summary.orders] == ["100.01", "100.01"]
    assert summary.benchmark_mean == "200.02"
    assert summary.benchmark_saving == "0.02"
