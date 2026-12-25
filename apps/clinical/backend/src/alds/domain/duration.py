"""按供应商和箱型编制报价时效条件，统一处理旧清单。"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

LABELS = {"gt": "超过", "ge": "不低于", "eq": "等于", "ne": "不等于", "lt": "低于", "le": "不超过"}
INTERVALS = {"between": "[]", "open": "()", "left_open": "(]", "right_open": "[)"}
# Each cut falls just before (0) or just after (1) an exact decimal value.
# Half-open spans let matching and union checks share the same boundary logic.
Cut = tuple[Decimal, int]
Span = tuple[Cut, Cut]
START: Cut = (Decimal(0), 1)
END: Cut = (Decimal("Infinity"), 0)


@dataclass(frozen=True)
class Condition:
    number: int
    label: str
    spans: tuple[Span, ...]

    @classmethod
    def compile(cls, number: int, rule: dict[str, Any]) -> "Condition":
        op = rule["operator"]
        h = Decimal(rule["hours"])
        before, after = (h, 0), (h, 1)
        if op in INTERVALS:
            upper = Decimal(rule["upper_hours"])
            left, right = INTERVALS[op][0], INTERVALS[op][1]
            return cls(
                number,
                f"{left}{h}, {upper}{right} 小时",
                (((h, int(left == "(")), (upper, int(right == "]"))),),
            )
        spans: dict[str, tuple[Span, ...]] = {
            "gt": ((after, END),),
            "ge": ((before, END),),
            "eq": ((before, after),),
            "ne": ((START, before), (after, END)),
            "lt": ((START, before),),
            "le": ((START, after),),
        }
        return cls(number, f"{LABELS[op]} {h} 小时", spans[op])

    def matches(self, hours: Decimal) -> bool:
        return any(lo <= (hours, 0) < hi for lo, hi in self.spans)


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
        self._by_box: dict[tuple[str, str], list[Condition]] = defaultdict(list)
        config = normalize(limit)
        if config["enabled"]:
            for number, rule in enumerate(config["rules"], 1):
                if not rule["enabled"]:
                    continue
                condition = Condition.compile(number, rule)
                for box in rule["boxes"]:
                    self._by_box[box["supplier"], box["box"]].append(condition)

    def warnings(self) -> list[str]:
        warnings = []
        for (supplier, box), conditions in self._by_box.items():
            name = f"{supplier} · {box}"
            seen: dict[tuple[Span, ...], int] = {}
            for c in conditions:
                first = seen.setdefault(c.spans, c.number)
                if first != c.number:
                    warnings.append(f"{name} 的规则 {first} 和 {c.number} 重复")
            end = START
            for lo, hi in sorted(span for spans in seen for span in spans):
                if lo > end:
                    break
                end = max(end, hi)
            if end == END:
                numbers = "、".join(map(str, seen.values()))
                warnings.append(f"{name} 的规则 {numbers} 覆盖全部时效，该箱型将无法使用")
        return warnings

    def exclusion(self, supplier: str, box: str, hours: str) -> str | None:
        conditions = self._by_box.get((supplier, box))
        if not conditions:
            return None
        actual = Decimal(hours)
        matches = [f"规则 {c.number}（{c.label}）" for c in conditions if c.matches(actual)]
        if not matches:
            return None
        return f"线路时效 {actual} 小时，命中{'、'.join(matches)}，已排除该箱型"
