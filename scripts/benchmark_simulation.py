"""隔离工作区端到端性能回放。用法见 docs/business-rules/business-review.md。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any
from unittest.mock import patch
from urllib.parse import quote

WORKBOOK = Path(__file__).resolve().parents[1] / "tests/fixtures/中集冷云_模拟测试订单_300票.xlsx"
REVIEW_FIELDS = (
    "plan_id",
    "center_id",
    "center_sap",
    "drug_sap",
    "unit",
    "hospital_city",
    "hospital_address",
    "arrival_time",
    "zone_raw",
)


def _adjust(client: Any, path: str, orders: list[dict[str, Any]]) -> float:
    """Change a single carton to a larger one with an explicit price, then discard."""
    for order in orders:
        proposal = next(
            p for p in order["proposals"] if p["supplier_id"] == order["selected_supplier_id"]
        )
        if len(proposal["segments"]) != 1:
            continue
        segment = proposal["segments"][0]
        if not segment["editable"] or segment["box_count"] != 1 or not segment["box_options"]:
            continue
        largest = max(segment["box_options"], key=lambda b: b["capacity"] or 0)
        if largest["box_id"] == segment["box_id"]:
            continue
        item = dict(
            unit_id=segment["unit_id"], box_id=largest["box_id"], box_count=1, unit_price="123.45"
        )
        endpoint = path + "/orders/" + quote(order["order_id"], safe="")
        start = perf_counter()
        preview = (
            client.post(endpoint + "/preview", json=dict(expected_revision=0, segments=[item]))
            .raise_for_status()
            .json()
        )
        elapsed = perf_counter() - start
        if preview["order"]["current_amount"] != "123.45":
            raise RuntimeError("改箱改价预览金额不符")
        client.post(
            endpoint + "/discard",
            json=dict(expected_revision=0, draft_id=preview["order"]["draft_id"]),
        ).raise_for_status()
        return elapsed * 1000
    raise RuntimeError("没有可换箱的单温区订单")


def run(args: argparse.Namespace) -> tuple[dict[str, float], str, dict[str, Any]]:
    # Do not import the web application in spawned solver processes.
    from fastapi.testclient import TestClient

    from alds.application import packing_service
    from alds.application.packing_worker import Worker
    from alds.bootstrap.application import create_app
    from alds.bootstrap.runtime_paths import RuntimePaths
    from alds.config.settings import Settings

    stats: dict[str, float] = {}
    with TemporaryDirectory(prefix="alds-benchmark-") as tmp:
        settings = Settings(
            host="127.0.0.1", port=18765, log_level="WARNING", paths=RuntimePaths.resolve(tmp)
        )
        start = perf_counter()
        app = create_app(settings)
        stats["初始化 ms"] = (perf_counter() - start) * 1000
        with TestClient(app, base_url="http://127.0.0.1/api/v1/") as client:
            client.headers["X-ALDS-Token"] = (
                client.get("session").raise_for_status().json()["token"]
            )
            start = perf_counter()
            if args.workbook:
                imported = client.post(
                    "orders/import", files={"file": (WORKBOOK.name, WORKBOOK.read_bytes())}
                )
            else:
                imported = client.post("orders/sample")
            rows = imported.raise_for_status().json()["orders"]
            if args.varied:
                # Exercise different packing problems, not just different ticket numbers.
                rows = [
                    dict(
                        row,
                        plan_id=f"V{i}-{row['plan_id']}",
                        unique_value=f"V{i}-{row['unique_value']}",
                        qty=str(1 + (int(row["qty"]) + 7 * i + j) % 24),
                    )
                    for i in range(args.varied // 50)
                    for j, row in enumerate(rows)
                ]
                client.put("orders", json={"rows": rows}).raise_for_status()
            elif args.copies > 1:
                rows = [
                    dict(row, plan_id=f"{i}-{row['plan_id']}")
                    for i in range(args.copies)
                    for row in rows
                ]
                client.put("orders", json={"rows": rows}).raise_for_status()
            stats["载入订单 ms"] = (perf_counter() - start) * 1000

            start = perf_counter()
            response = client.get("datasets").raise_for_status()
            home = response.json()
            size = len(response.content)
            if "order_summary" in home:
                suppliers = home["suppliers"]
                if home["order_summary"]["row_count"] != len(rows):
                    raise RuntimeError("订单摘要行数不符")
            else:  # Also run against the pre-optimization checkout.
                orders = client.get("orders").raise_for_status()
                carriers = client.get("datasets/suppliers").raise_for_status()
                size += len(orders.content) + len(carriers.content)
                suppliers = carriers.json()
            stats["首页数据接口合计 ms"] = (perf_counter() - start) * 1000
            stats["首页响应 B"] = size
            review = dict(
                rows=[{k: r[k] for k in REVIEW_FIELDS} for r in rows],
                origin="苏州",
                suppliers=suppliers,
            )
            start = perf_counter()
            client.post("datasets/review", json=review).raise_for_status().json()
            stats["核对 ms"] = (perf_counter() - start) * 1000
            parameters = dict(
                mode=args.mode,
                strategy="cost",
                suppliers=suppliers,
                alpha="0.80",
                default_origin_city="苏州",
            )
            calls = []
            requests = []
            original_run, original_problem = Worker.run, packing_service.problem

            def count_run(*a: Any, **kw: Any) -> Any:
                calls.append(1)
                return original_run(*a, **kw)

            def count_problem(*a: Any, **kw: Any) -> Any:
                requests.append(1)
                return original_problem(*a, **kw)

            with (
                patch.object(Worker, "run", count_run),
                patch.object(packing_service, "problem", count_problem),
            ):
                start = perf_counter()
                result = (
                    client.post("simulations", json={"parameters": parameters})
                    .raise_for_status()
                    .json()
                )
                stats["模拟 ms"] = (perf_counter() - start) * 1000
            stats["求解请求"] = len(calls)
            stats["批内复用"] = len(requests) - len(calls)
            covered = result["cost_summary"]["covered"]
            pending = len(result["pending_orders"])
            expected = 115 if args.workbook else (args.varied or 50 * args.copies)
            if covered != expected or pending != (185 if args.workbook else 0):
                raise RuntimeError(f"覆盖 {covered} 票，待维护 {pending} 票，不能比较耗时")
            path = "simulations/" + result["simulation_id"]
            start = perf_counter()
            client.get(path).raise_for_status().json()
            stats["读取 ms"] = (perf_counter() - start) * 1000
            start = perf_counter()
            if not client.get(path + "/validation").raise_for_status().json()["valid"]:
                raise RuntimeError("模拟校验失败")
            stats["校验 ms"] = (perf_counter() - start) * 1000
            stats["单票改箱改价 ms"] = _adjust(client, path, result["orders"])
            start = perf_counter()
            for order in result["orders"][:50]:
                oid = quote(order["order_id"], safe="")
                payload = dict(expected_revision=0, supplier_id=order["selected_supplier_id"])
                client.post(
                    f"{path}/orders/{oid}/preview", params={"persist": False}, json=payload
                ).raise_for_status()
            stats["50 票逐票预览 ms"] = (perf_counter() - start) * 1000
            reviewed = client.get(path).raise_for_status().json()
            if any(o["draft_id"] or o["revision"] for o in reviewed["orders"]):
                raise RuntimeError("逐票预览不应保存草稿或修改订单版本")
            for key in ("simulation_id", "created_at"):
                result.pop(key)
            digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
            total = result["cost_summary"]["current"]
            summary = f"覆盖 {covered}，待维护 {pending}，运费 {total} 元"
            summary += f"，结果 SHA-256 {digest}"
    return stats, summary, result


def first_difference(left: Any, right: Any, path: str = "$") -> str:
    """Report a field path without logging the order contents."""
    if type(left) is not type(right):
        return path
    if isinstance(left, dict):
        for key in sorted(left.keys() | right.keys()):
            child = f"{path}.{key}"
            if key not in left or key not in right:
                return child
            if diff := first_difference(left[key], right[key], child):
                return diff
    elif isinstance(left, list):
        if len(left) != len(right):
            return f"{path}.length"
        for i, (a, b) in enumerate(zip(left, right, strict=True)):
            if diff := first_difference(a, b, f"{path}[{i}]"):
                return diff
    elif left != right:
        return path
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["scalar", "enforce_3d"], default="enforce_3d")
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--varied", type=int, choices=[100, 300], help="按行改变数量的多温区合成订单"
    )
    source.add_argument("--copies", type=int, default=1)
    source.add_argument("--workbook", action="store_true", help="初始主数据 + 300 票工作簿")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if min(args.copies, args.runs) < 1:
        parser.error("copies 和 runs 须为正整数")
    samples = []
    baseline = None
    differences = []
    for index in range(1, args.runs + 1):
        stats, summary, result = run(args)
        print(f"第 {index} 次，模拟 {stats['模拟 ms']:.1f} ms，{summary}", flush=True)
        samples.append(stats)
        if baseline is None:
            baseline, reference = result, summary
        elif summary != reference:
            differences.append((index, first_difference(baseline, result) or "JSON 编码"))
        del result
    if differences:
        raise RuntimeError(f"与首次回放不一致的轮次及首个差异字段 {differences}")
    print(f"{args.mode} cost {args.runs} 次，{reference}")
    for name in samples[0]:
        print(f"{name} 中位数 {median(s[name] for s in samples):.1f}")
    if sys.platform != "win32":
        import resource

        divisor = 1024**2 if sys.platform == "darwin" else 1024
        for label, who in (
            ("主进程", resource.RUSAGE_SELF),
            ("最大子进程", resource.RUSAGE_CHILDREN),
        ):
            print(f"{label} RSS 峰值 {resource.getrusage(who).ru_maxrss / divisor:.1f} MiB")


if __name__ == "__main__":
    main()
