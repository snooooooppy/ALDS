"""隔离示例库性能回放。用法见 docs/business-rules/business-review.md。"""

from __future__ import annotations

import argparse
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import quote


def run(strategy: str, mode: str, copies: int) -> tuple[float, float, float, str]:
    # Do not import the web application in spawned solver processes.
    from fastapi.testclient import TestClient

    from alds.bootstrap.application import create_app
    from alds.bootstrap.runtime_paths import RuntimePaths
    from alds.config.settings import Settings

    with TemporaryDirectory(prefix="alds-benchmark-") as tmp:
        settings = Settings(
            host="127.0.0.1", port=18765, log_level="WARNING", paths=RuntimePaths.resolve(tmp)
        )
        with TestClient(create_app(settings), base_url="http://127.0.0.1/api/v1/") as client:
            # API calls use the same session protection as the workbench.
            client.headers["X-ALDS-Token"] = (
                client.get("session").raise_for_status().json()["token"]
            )
            sample = client.post("orders/sample").raise_for_status().json()
            if copies > 1:
                rows = [
                    dict(row, plan_id=f"{i}-{row['plan_id']}")
                    for i in range(copies)
                    for row in sample["orders"]
                ]
                client.put("orders", json={"rows": rows}).raise_for_status()
            suppliers = client.get("datasets/suppliers").raise_for_status().json()
            parameters = dict(
                mode=mode,
                strategy=strategy,
                suppliers=suppliers,
                alpha="0.80",
                default_origin_city="苏州",
            )
            start = perf_counter()
            result = (
                client.post("simulations", json={"parameters": parameters})
                .raise_for_status()
                .json()
            )
            elapsed = perf_counter() - start
            path = "simulations/" + result["simulation_id"]
            start = perf_counter()
            client.get(path).raise_for_status().json()
            read = perf_counter() - start
            items = [
                dict(
                    order_id=o["order_id"],
                    supplier_id=o["selected_supplier_id"],
                    expected_revision=0,
                )
                for o in result["orders"][:50]
            ]
            start = perf_counter()
            for item in items:
                oid = quote(item.pop("order_id"), safe="")
                client.post(f"{path}/orders/{oid}/preview", json=item).raise_for_status()
            apply = perf_counter() - start
            if len(items) != 50 or result["cost_summary"]["covered"] != 50 * copies:
                raise RuntimeError("示例未完整计价或预览失败，不能比较耗时")
            return elapsed, read, apply, result["cost_summary"]["current"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", choices=["boxes", "cost", "balanced"], default="boxes")
    parser.add_argument("--mode", choices=["scalar", "enforce_3d"], default="enforce_3d")
    parser.add_argument("--copies", type=int, default=1)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if min(args.copies, args.runs) < 1:
        parser.error("copies 和 runs 须为正整数")
    samples = [run(args.strategy, args.mode, args.copies) for _ in range(args.runs)]
    totals = sorted({s[3] for s in samples})
    print(f"{args.mode} {args.strategy} {args.copies * 50} 票，运费 {totals} 元")
    for i, name in enumerate(("模拟", "读取", "50 票逐票预览")):
        print(f"{name}中位数 {median(s[i] for s in samples) * 1000:.1f} ms")


if __name__ == "__main__":
    main()
