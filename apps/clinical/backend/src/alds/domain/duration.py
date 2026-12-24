"""按供应商和箱型编制报价时效条件，统一处理旧清单。"""

import operator
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal
from typing import Any

OPERATORS: dict[str, tuple[Callable[[Decimal, Decimal], bool], str]] = {
    "gt": (operator.gt, "超过"),
    "ge": (operator.ge, "不低于"),
    "eq": (operator.eq, "等于"),
    "ne": (operator.ne, "不等于"),
    "lt": (operator.lt, "低于"),
    "le": (operator.le, "不超过"),
}


def normalize(limit: dict[str, Any] | None) -> dict[str, Any]:
    if limit is None:
        return {"enabled": False, "rules": []}
    if "boxes" not in limit or "rules" in limit:
        return limit
    # Only the previous single-list format implied a fixed threshold.
    current = dict(limit)
    boxes = current.pop("boxes")
    current["rules"] = [dict(enabled=True, operator="gt", hours="24", boxes=boxes)] if boxes else []
    return current


class DurationRules:
    def __init__(self, limit: dict[str, Any] | None):
        self._by_box: dict[tuple[str, str], list[tuple[int, str, Decimal]]] = defaultdict(list)
        config = normalize(limit)
        if config["enabled"]:
            for number, rule in enumerate(config["rules"], 1):
                if not rule["enabled"]:
                    continue
                condition = (number, rule["operator"], Decimal(rule["hours"]))
                for box in rule["boxes"]:
                    self._by_box[box["supplier"], box["box"]].append(condition)

    def exclusion(self, supplier: str, box: str, hours: str) -> str | None:
        conditions = self._by_box.get((supplier, box))
        if not conditions:
            return None
        actual = Decimal(hours)
        matches = [
            f"规则 {number}（{OPERATORS[op][1]} {threshold:f} 小时）"
            for number, op, threshold in conditions
            if OPERATORS[op][0](actual, threshold)
        ]
        if not matches:
            return None
        return f"线路时效 {actual:f} 小时，命中{'、'.join(matches)}，已排除该箱型"
