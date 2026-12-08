# -*- coding: utf-8 -*-
"""工作台 v8 HTTP 层验收（真实起服务、真实发请求、不写 xlsx）。

覆盖用户反馈的 P132/P134/P143/P145 端到端接口行为：
* 多温区逐温区人工指定、P143 一行两温区拆分；
* 已放行票再次修改（recalc 只带段 / save_order 只带段）；
* 块内段可读回、状态「人工指定·已计入」；
* W-2：P143 块状态与成本汇总同源；
* 页面确实加载了 v8 的批量工具条/批量编辑/修改入口。

用法：``cd prototype && python qa_v8_http.py``
"""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)
RESULTS = []
BASE = ""


def chk(cid, name, cond, detail=""):
    RESULTS.append({"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)})
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def _req(path, body=None, raw=False):
    url = BASE + path
    if body is None:
        rq = urllib.request.Request(url, method="GET")
    else:
        rq = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                    headers={"Content-Type": "application/json"},
                                    method="POST")
    try:
        with urllib.request.urlopen(rq, timeout=120) as r:
            data = r.read()
            return r.status, data if raw else json.loads(data.decode("utf-8"))
    except urllib.error.HTTPError as e:
        data = e.read()
        try:
            return e.code, json.loads(data.decode("utf-8"))
        except Exception:
            return e.code, {"ok": False, "error": data.decode("utf-8", "replace")}


def _ping(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def start_server():
    global BASE
    before = {p for p in range(18765, 18785) if _ping(p)}
    log = open(OUT / "qa_v8_http_server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "workbench.py", "--no-browser"],
                            stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    for _ in range(100):
        for p in range(18765, 18785):
            if p in before or not _ping(p):
                continue
            BASE = f"http://127.0.0.1:{p}"
            print(f"已自起服务：{BASE}")
            return proc
        time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("服务未能启动，见 output/qa_v8_http_server.log")


def stop_server(proc):
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _post(path, body):
    return _req(path, body)


def _segs(block):
    return [(s["zone_id"], s["box_id"], int(s["n_boxes"]), s["unit_price"])
            for s in block["segments"]]


def main():
    proc = start_server()
    try:
        rows = _post("/api/load_example", {})[1]["data"]["rows"]
        params = {"suppliers": ["S1", "S2", "S3"], "default_origin_city": "苏州",
                  "alpha": "0.80", "order_rows": rows}
        st, sim = _post("/api/simulate", params)
        base = sim["data"]["result"]
        blocks = {b["plan_no"]: b for b in sim["data"]["order_blocks"]}

        print("\n=== h01 块装配（HTTP） ===")
        chk("h01-01", "P132 候选箱型全部有报价",
            all(o["has_rate"] for o in blocks["P132"]["segments"][0]["box_options"]),
            [(o["box_id"], o["has_rate"]) for o in blocks["P132"]["segments"][0]["box_options"]])
        chk("h01-02", "P134 Z_2_8 候选按订单城市计算、全部有报价",
            all(o["has_rate"] for o in blocks["P134"]["segments"][0]["box_options"]),
            [(o["box_id"], o["has_rate"]) for o in blocks["P134"]["segments"][0]["box_options"]])
        chk("h01-03", "P143 拆成两行两段、状态红级阻断",
            len(blocks["P143"]["rows"]) == 2
            and len(blocks["P143"]["segments"]) == 2
            and blocks["P143"]["status"]["text"] == "红级阻断",
            [(r["zone_label"], r["qty_text"]) for r in blocks["P143"]["rows"]])
        chk("h01-04", "assign 下发按供应商候选与当前值",
            "box_by_supplier" in blocks["P134"]["assign"]
            and len(blocks["P134"]["assign"]["current"]) == 2,
            list(blocks["P134"]["assign"].get("box_by_supplier", {}).keys()))

        def rec(oid, **kw):
            nonlocal base
            body = {"order_id": oid, "params": params, "base_result": base}
            body.update(kw)
            s, d = _post("/api/recalc_order", body)
            if s == 200 and d["data"].get("result_comparisons") is not None:
                base["comparisons"] = d["data"]["result_comparisons"]
            return s, d

        p132, p134 = "P132|1029|0010000032", "P134|1029|0010000034"
        p143, p145 = "P143|1032|0010000043", "P145|1032|0010000045"

        print("\n=== h02 P132/P134 保存后可改（HTTP） ===")
        s, d = rec(p132, manual={"segments": [
            {"zone_id": "Z_2_8", "box_id": "BX130", "n_boxes": 1, "unit_price": ""}],
            "supplier_id": "S1"})
        chk("h02-01", "P132 首次人工指定 200 / 630.00 / 段可读回",
            s == 200 and d["data"]["total_amount"] == "630.00"
            and _segs(d["data"]["block"]) == [("Z_2_8", "BX130", 1, "630.00")],
            (s, d["data"].get("total_amount"), _segs(d["data"]["block"])))
        s, d = rec(p132, segments=[{"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 2}])
        chk("h02-02", "P132 已放行后内联改箱型：200 / 600.00 / 仍已计入",
            s == 200 and d["data"]["total_amount"] == "600.00"
            and d["data"]["block"]["status"]["text"] == "人工指定·已计入",
            (s, d["data"].get("total_amount")))
        s, d = _post("/api/save_order", {"order_id": p132, "params": params,
                                         "base_result": base,
                                         "segments": [{"zone_id": "Z_2_8", "box_id": "BX56",
                                                       "n_boxes": 1}]})
        chk("h02-03", "P132 已放行后保存（只带段）：390.00 / released",
            s == 200 and d["data"]["amount"] == "390.00"
            and d["data"].get("released") is True,
            (s, d["data"].get("amount")))
        base2 = sim["data"]["result"]
        base = base2
        s, d = rec(p134, manual={"segments": [
            {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": ""},
            {"zone_id": "Z_15_25", "box_id": "BX28", "n_boxes": 1, "unit_price": ""}],
            "supplier_id": "S2"})
        chk("h02-04", "P134 两温区分别指定 200 / 520.80 / 两段",
            s == 200 and d["data"]["total_amount"] == "520.80"
            and len(_segs(d["data"]["block"])) == 2,
            (s, d["data"].get("total_amount"), _segs(d["data"]["block"])))
        s, d = rec(p134, segments=[{"zone_id": "Z_2_8", "box_id": "BX56", "n_boxes": 2}])
        chk("h02-05", "P134 只改 Z_2_8：937.44 且 Z_15_25 保留",
            s == 200 and d["data"]["total_amount"] == "937.44"
            and _segs(d["data"]["block"])[1] == ("Z_15_25", "BX28", 1, "260.40"),
            (s, d["data"].get("total_amount"), _segs(d["data"]["block"])))

        print("\n=== h03 P143/P145（HTTP） ===")
        # 重新 simulate 一份干净结果：前面的 recalc 会原地改 base，
        # 若复用会把 P132/P134 的人工票带进 P143 的 covered/blocked 断言。
        _st, sim3 = _post("/api/simulate", params)
        base = sim3["data"]["result"]
        s, d = rec(p143, manual={"segments": [
            {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": ""},
            {"zone_id": "Z_15_25", "box_id": "BX28", "n_boxes": 2, "unit_price": ""}],
            "supplier_id": "S1"})
        chk("h03-01", "P143 两温区分别指定 200 / 900.00",
            s == 200 and d["data"]["total_amount"] == "900.00"
            and _segs(d["data"]["block"]) == [("Z_2_8", "BX28", 1, "300.00"),
                                              ("Z_15_25", "BX28", 2, "300.00")],
            (s, d["data"].get("total_amount"), _segs(d["data"]["block"])))
        chk("h03-02", "P143 人工放行后覆盖票数 +1、红级 -1",
            d["data"]["cost_summary"]["covered"] == 37
            and d["data"]["cost_summary"]["blocked"] == 10,
            (d["data"]["cost_summary"]["covered"], d["data"]["cost_summary"]["blocked"]))
        base = sim["data"]["result"]
        s, d = rec(p145, manual={"segments": [
            {"zone_id": "Z_2_8", "box_id": "BX130", "n_boxes": 2, "unit_price": "400"}],
            "supplier_id": "S1",
            "order_fields": {"医院所在城市": "南京市"},
            "missing_fields": ["单价（元/箱）"]})
        chk("h03-03", "P145 未知温区补齐：800.00 且块展示 2-8℃",
            s == 200 and d["data"]["total_amount"] == "800.00"
            and d["data"]["block"]["rows"][0]["zone_label"] == "2-8℃",
            (s, d["data"].get("total_amount")))

        print("\n=== h04 页面与批量入口（HTTP） ===")
        s, page = _req("/", raw=True)
        txt = page.decode("utf-8", "replace")
        chk("h04-01", "页面包含 batchApply / batchSave / openBatchEdit",
            all(x in txt for x in ("batchApply", "batchSave", "openBatchEdit")), "v8")
        chk("h04-02", "页面包含按温区选择器与「修改人工指定」",
            all(x in txt for x in ('id="bZone"', 'id="bQtyZone"', "修改人工指定")), "v8")
        chk("h04-03", "页面不再用旧「批量箱型仅单温区」过滤",
            "segs.length!==1" not in txt.replace(" ", ""), "已移除")
        chk("h04-04", "首页 200 且为单页 HTML", s == 200 and "<html" in txt.lower(),
            f"HTTP {s} bytes={len(page)}")
    finally:
        stop_server(proc)

    passed = sum(1 for r in RESULTS if r["pass"])
    total = len(RESULTS)
    print("\n" + "=" * 70)
    print(f"  v8 HTTP: {passed}/{total} 通过")
    print("=" * 70)
    (OUT / "qa_v8_http_results.json").write_text(
        json.dumps({"passed": passed, "total": total, "results": RESULTS},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
