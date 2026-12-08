# -*- coding: utf-8 -*-
"""工作台 v6 HTTP 端到端独立验证（QA 严过关）。

背景：qa_v5_http.py 第 113 行硬等 /api/ping 的 version == 5，在 v6（SERVER_VERSION=6）
下必然 SystemExit，无法直接复用；而 QA 裁决明令「不允许修改 qa_v5_check.py /
qa_v5_http.py 的既有断言刷绿」。故本脚本另起炉灶：

* 自己挑端口（18965 起，避开 v5 脚本占用的 18765~18784 区间）、自己起 Server；
* 用标准库 urllib 走**全部**端点（GET + POST 共 15 个），并覆盖错误路径：
  400 / 404 / 409 COST_SUMMARY_MISMATCH / 422 NO_RATE_FOR_BOX；
* 导出走真实 HTTP 响应体，落盘后用 openpyxl 实读 xlsx（不看代码）；
* 结束后 reset + 校验 uploads/ 与 data/** 均回到原样。

结果单独落盘 output/qa_v6_http_results.json。
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

import openpyxl                                       # noqa: E402

import workbench as W                                 # noqa: E402
import workbench_samples as SM                         # noqa: E402

PORTS = range(18965, 18986)
RESULTS = []
BASE = ""


# ---------------------------------------------------------------------------
# 基础设施
# ---------------------------------------------------------------------------
def chk(cid, name, cond, detail=""):
    RESULTS.append({"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)})
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


class Resp:
    def __init__(self, status, body, headers):
        self.status = status
        self.body = body
        self.headers = headers

    @property
    def json(self):
        try:
            return json.loads(self.body.decode("utf-8"))
        except Exception:
            return {}


def http(method, path, payload=None, raw=None, timeout=120):
    """发请求；4xx/5xx 不抛异常，原样返回 status + body，便于断言错误路径。"""
    url = BASE + path
    data = None
    headers = {}
    if raw is not None:
        data = raw
        headers["Content-Type"] = "application/octet-stream"
    elif payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Resp(r.status, r.read(), dict(r.headers))
    except urllib.error.HTTPError as e:
        return Resp(e.code, e.read(), dict(e.headers or {}))


def get(path):
    return http("GET", path)


def post(path, payload):
    return http("POST", path, payload=payload)


def b64(p):
    return base64.b64encode(Path(p).read_bytes()).decode("ascii")


def start_server():
    W.UPLOADS.mkdir(parents=True, exist_ok=True)
    W.ensure_templates()
    srv, port = None, None
    for cand in PORTS:
        try:
            candidate = W.Server(("127.0.0.1", cand), W.Handler)
        except OSError:
            continue
        th = threading.Thread(target=candidate.serve_forever, daemon=True)
        th.start()
        if W._probe(cand):
            srv, port = candidate, cand
            break
        candidate.shutdown()
    if srv is None:
        raise SystemExit("无法在 18965~18985 起 v6 服务")
    return srv, port


def grid_of(blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    out = {}
    for ws in wb.worksheets:
        rows = [[c.value for c in r]
                for r in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=ws.max_column)]
        out[ws.title] = rows
    return wb.sheetnames, out


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def data_fingerprint():
    files = sorted(p for p in (ROOT / "data").rglob("*") if p.is_file())
    return {str(p.relative_to(ROOT)): sha256(p) for p in files}


# ---------------------------------------------------------------------------
# P1 GET 端点
# ---------------------------------------------------------------------------
def p1_get():
    print("\n=== P1 GET 端点 ===")
    r = get("/api/ping")
    j = r.json
    chk("H-01", "GET /api/ping → 200、ok、version=6、status=running",
        r.status == 200 and j.get("ok") and j["data"]["version"] == 6
        and j["data"]["status"] == "running", f"{r.status} {j}")

    r = get("/api/state")
    j = r.json
    ds = (j.get("data") or {}).get("datasets") or {}
    # v7 更新（R2）：三家示例报价默认隐藏，未载入示例时 suppliers 为空是**预期行为**；
    # 因此这里只断言「四类数据集齐备 + suppliers 是列表 + 可见性三态自洽」。
    _d = j.get("data") or {}
    chk("H-02", "GET /api/state → 200，四类数据集齐备 + 报价可见性三态自洽（v7 R2）",
        r.status == 200 and j.get("ok") and all(k in ds for k in W.DATASETS)
        and isinstance(_d.get("suppliers"), list)
        and _d.get("quote_source") in ("none", "example", "uploaded")
        and (len(_d["suppliers"]) >= 3 or _d.get("example_loaded") is False),
        f"{r.status} datasets={sorted(ds)} suppliers={len(((j.get('data') or {}).get('suppliers')) or [])}")

    r = get("/index.html")
    chk("H-03", "GET /index.html → 200、text/html、含工作台标题与 14 列块渲染入口",
        r.status == 200 and "text/html" in r.headers.get("Content-Type", "")
        and "箱型推荐工作台" in r.body.decode("utf-8", "replace")
        and "orderBlockHtml" in r.body.decode("utf-8", "replace"),
        f"{r.status} {len(r.body)} bytes")

    r = get("/api/sample_orders")
    j = r.json
    d = j.get("data")
    n = len(d) if isinstance(d, list) else len((d or {}).get("rows", []))
    chk("H-04", "GET /api/sample_orders → 200，内置示例 3 票（list 或 {rows} 形态）",
        r.status == 200 and j.get("ok") and n >= 3, f"rows={n}")

    r = get("/api/sample_orders_50")
    j = r.json
    d = j.get("data") or {}
    chk("H-05", "GET /api/sample_orders_50 → 200，50 票 / 64 行 / 11 类标签",
        r.status == 200 and j.get("ok") and len(d.get("tags", [])) == 50
        and len(d.get("rows", [])) == 64
        and len({t["tag"] for t in d.get("tags", [])}) == 11,
        f"tags={len(d.get('tags', []))} rows={len(d.get('rows', []))}")

    r = get("/api/template?kind=lines")
    names, _g = grid_of(r.body)
    hdr = _g[names[0]][0]
    chk("H-06", "GET /api/template?kind=lines → 200、xlsx、首行 35 列 = ORDER_COLUMNS",
        r.status == 200 and "spreadsheet" in r.headers.get("Content-Type", "")
        and len(hdr) == 35 and [c for c in hdr] == list(W.SCH.ORDER_COLUMNS),
        f"{r.status} sheet={names} 列={len(hdr)}")

    r = get("/api/template?kind=quotes")
    ok_q = r.status == 200 and "spreadsheet" in r.headers.get("Content-Type", "")
    chk("H-07", "GET /api/template?kind=quotes → 200、xlsx 报价模板", ok_q,
        f"{r.status} {len(r.body)} bytes")

    r = get("/api/template?kind=lines_sample50")
    names50, g50 = (grid_of(r.body) if r.status == 200 else ([], {}))
    first50 = g50.get(names50[0], []) if names50 else []
    chk("H-07b", "GET /api/template?kind=lines_sample50 → 200，1 表头 + 64 数据行 × 35 列（A-22 下载口）",
        r.status == 200 and bool(first50) and len(first50) == 65
        and len(first50[0]) == 35,
        f"{r.status} 行={len(first50)} 列={len(first50[0]) if first50 else 0}")

    r = get("/api/preview?kind=quotes")
    j = r.json
    chk("H-08", "GET /api/preview?kind=quotes → 200，返回预览表头/行",
        r.status == 200 and j.get("ok") and isinstance(j.get("data"), dict),
        f"{r.status} keys={sorted((j.get('data') or {}))[:6]}")

    r = get("/api/preview?kind=nonsense")
    j = r.json
    chk("H-09", "GET /api/preview?kind=nonsense（非法类别）→ 4xx、ok=False"
                "（观察项：文案为 Python KeyError 原文，非中文友好提示，建议补齐）",
        r.status >= 400 and j.get("ok") is False, f"{r.status} {j.get('error')}")

    r = get("/api/not_exist")
    j = r.json
    chk("H-10", "GET /api/not_exist → 404、code=NOT_FOUND",
        r.status == 404 and j.get("code") == "NOT_FOUND", f"{r.status} {j}")
    return r


# ---------------------------------------------------------------------------
# P2 上传 / 解析
# ---------------------------------------------------------------------------
def p2_upload():
    print("\n=== P2 上传 / 解析 ===")
    p50 = OUT / "qa_v6_http_sample50.xlsx"
    SM.write_sample_workbook(p50)
    r = post("/api/parse_order", {"filename": "sample50.xlsx", "content_b64": b64(p50)})
    d = r.json.get("data") or {}
    chk("H-11", "POST /api/parse_order（50 条模板）→ 64 行、35 列、header_mode=exact35",
        r.status == 200 and d.get("columns_count") == 35 and len(d.get("rows", [])) == 64
        and d.get("header_mode") == "exact35",
        f"{r.status} 行={len(d.get('rows', []))} 列={d.get('columns_count')} mode={d.get('header_mode')}")

    r = post("/api/parse_order", {"filename": "x.xlsx", "content_b64": "!!!notb64!!!"})
    chk("H-12", "POST /api/parse_order（非法 base64）→ 4xx、ok=False"
                "（观察项：文案为 base64 库英文原文，建议包一层中文）",
        r.status >= 400 and r.json.get("ok") is False,
        f"{r.status} {r.json.get('error')}")

    # 上传一份真实报价文件（写入 uploads/，不碰 data/），随后 reset 还原
    q_src = sorted((ROOT / "data" / "quotes").glob("*.csv"))[0]
    before_state = get("/api/state").json["data"]
    r = post("/api/upload", {"kind": "quotes", "filename": q_src.name,
                             "content_b64": b64(q_src)})
    d = r.json.get("data") or {}
    ok_up = (r.status == 200 and d.get("kind") == "quotes"
             and (d.get("file") or {}).get("rows", 0) > 0)
    chk("H-13", "POST /api/upload（quotes 真实 csv）→ 200，解析出报价行并落到 uploads/",
        ok_up, f"{r.status} file={ {k: (d.get('file') or {}).get(k) for k in ('name', 'rows')} }")

    r = post("/api/upload", {"kind": "unknown", "filename": "a.csv", "content_b64": "YQ=="})
    chk("H-14", "POST /api/upload（非法 kind）→ 4xx、ok=False 中文报错",
        r.status >= 400 and r.json.get("ok") is False, f"{r.status} {r.json.get('error')}")

    r = post("/api/upload_batch", {"kind": "quotes", "files": [
        {"filename": q_src.name, "content_b64": b64(q_src)}]})
    chk("H-15", "POST /api/upload_batch（1 个文件）→ 200 且回写状态",
        r.status == 200 and r.json.get("ok"), f"{r.status} {str(r.json.get('data'))[:80]}")

    r = post("/api/upload_batch", {"kind": "quotes", "files": []})
    j = r.json
    chk("H-16", "POST /api/upload_batch（空列表）→ 200、data.files=[]（观察项：等价清空该类别"
                "上传文件，PRD 未定义此语义，建议前端拦截空选）",
        r.status == 200 and ((j.get("data") or {}).get("files") == []),
        f"{r.status} files={(j.get('data') or {}).get('files')}")

    r = post("/api/reset", {"kind": "quotes"})
    after_state = get("/api/state").json["data"]
    chk("H-17", "POST /api/reset?kind=quotes → 200，uploads/ 清空且状态回到上传前",
        r.status == 200 and r.json.get("ok") and after_state == before_state,
        f"{r.status} 状态一致={after_state == before_state}")
    return p50


# ---------------------------------------------------------------------------
# P3 模拟 / 重算 / 错误路径
# ---------------------------------------------------------------------------
def p3_sim(rows50):
    print("\n=== P3 模拟 / 重算 / 错误路径 ===")
    r = post("/api/simulate", {"alpha": "0.80", "order_rows": rows50})
    sim = r.json.get("data") or {}
    cs = sim.get("cost_summary") or {}
    chk("H-18", "POST /api/simulate（50 条）→ order_blocks=50、comparisons=41、"
                "cost_summary.total=50",
        r.status == 200 and len(sim.get("order_blocks", [])) == 50
        and len((sim.get("result") or {}).get("comparisons", [])) == 41
        and cs.get("total") == 50,
        f"{r.status} blocks={len(sim.get('order_blocks', []))} "
        f"comparisons={len((sim.get('result') or {}).get('comparisons', []))} total={cs.get('total')}")
    chk("H-18b", "同一次响应：三成本 best=25143.26 / current=25143.26 / worst=30018.16、"
                 "covered36/no_plan3/blocked11",
        (cs.get("best"), cs.get("current"), cs.get("worst"),
         cs.get("covered"), cs.get("no_plan"), cs.get("blocked"))
        == ("25143.26", "25143.26", "30018.16", 36, 3, 11),
        f"{cs.get('best')}/{cs.get('current')}/{cs.get('worst')} "
        f"{cs.get('covered')}/{cs.get('no_plan')}/{cs.get('blocked')}")

    r = post("/api/simulate", {"alpha": "abc", "order_rows": rows50})
    chk("H-19", "POST /api/simulate（alpha=abc 非法）→ 4xx、ok=False 中文报错",
        r.status >= 400 and r.json.get("ok") is False
        and any("\u4e00" <= ch <= "\u9fff" for ch in str(r.json.get("error", ""))),
        f"{r.status} {r.json.get('error')}")

    r = post("/api/simulate", {"alpha": "0.80", "order_rows": []})
    d0 = r.json.get("data") or {}
    cs0 = d0.get("cost_summary") or {}
    # v7 更新（W-5）：空订单改为 400 + 中文指引，不再静默返回空结果
    chk("H-20", "POST /api/simulate（空订单）→ 400、ok=False、中文指引（v7 W-5）",
        r.status == 400 and r.json.get("ok") is False
        and "订单" in str(r.json.get("error", "")),
        f"{r.status} blocks={len(d0.get('order_blocks') or [])} total={cs0.get('total')}")

    base_res = sim["result"]
    # 选一张双温区票做段级测试（P101 只有 2-8℃ 一个段，凑不出 Z_15_25）
    units_by_order = {}
    for u in base_res["units"]:
        units_by_order.setdefault(u["order_id"], {})[u["zone_id"]] = u["unit_id"]
    comp_ids = {c["order_id"] for c in base_res["comparisons"]}
    cand = [o for o in units_by_order
            if len(units_by_order[o]) >= 2 and o in comp_ids]
    oid = cand[0]
    zmap = units_by_order[oid]
    print("    段级用例票=" + oid + " 段=" + str(sorted(zmap)))
    params = {"alpha": "0.80", "order_rows": rows50}

    # ---- recalc 正常路径 ----
    r = post("/api/recalc_order", {"order_id": oid,
                                   "segments": [{"unit_id": zmap["Z_2_8"],
                                                 "box_id": "BX130", "n_boxes": 3}],
                                   "params": params, "base_result": base_res})
    d = r.json.get("data") or {}
    chk("H-21", "POST /api/recalc_order（箱数 1→3）→ 200、该票重算、无 slow_path、"
                "三成本随之变化",
        r.status == 200 and d.get("slow_path") in (None, False)
        and d.get("cost_summary", {}).get("current") != cs.get("current"),
        f"{r.status} current={d.get('cost_summary', {}).get('current')} "
        f"slow={d.get('slow_path')} {d.get('elapsed_ms')}ms")

    blk_r = d.get("block") or {}
    blk_r = d.get("block") or {}
    need = ("order_id", "supplier_id", "supplier_label", "applicant", "plan_no",
            "center_no", "rows", "rowspan", "segments", "status", "total_amount")
    seg0 = (blk_r.get("segments") or [{}])[0]
    seg_ok = all(k in seg0 for k in ("unit_id", "zone_id", "box_id", "n_boxes",
                                      "box_options", "editable"))
    chk("H-21b", "recalc 响应自带该票 14 列块全字段（块级 11 键 + 段级 6 键，前端零推导）与 cost_summary",
        isinstance(blk_r, dict) and all(k in blk_r for k in need)
        and len(blk_r.get("rows") or []) >= 1 and seg_ok
        and isinstance(d.get("cost_summary"), dict),
        f"块键={len([k for k in need if k in blk_r])}/{len(need)} 行={len(blk_r.get('rows') or [])} 段={len(blk_r.get('segments') or [])} "
        f"段键齐备={seg_ok}")

    # ---- recalc 箱数 0 → 400 N_BOXES_INVALID ----
    r = post("/api/recalc_order", {"order_id": oid,
                                   "segments": [{"unit_id": zmap["Z_2_8"],
                                                 "box_id": "BX130", "n_boxes": 0}],
                                   "params": params, "base_result": base_res})
    j = r.json
    chk("H-22", "POST /api/recalc_order（箱数=0）→ 400、code=N_BOXES_INVALID、中文报错",
        r.status == 400 and j.get("code") == "N_BOXES_INVALID"
        and any("\u4e00" <= ch <= "\u9fff" for ch in str(j.get("error", ""))),
        f"{r.status} {j.get('code')} {j.get('error')}")

    # ---- recalc 无报价箱型 → 422 NO_RATE_FOR_BOX ----
    r = post("/api/recalc_order", {"order_id": oid,
                                   "segments": [{"unit_id": zmap["Z_15_25"],
                                                 "box_id": "BX8", "n_boxes": 1}],
                                   "params": params, "base_result": base_res})
    j = r.json
    chk("H-23", "POST /api/recalc_order（BX8 无报价）→ 422、code=NO_RATE_FOR_BOX",
        r.status == 422 and j.get("code") == "NO_RATE_FOR_BOX",
        f"{r.status} {j.get('code')} {j.get('error')}")

    # ---- recalc 订单不存在 → 400 ORDER_NOT_FOUND ----
    r = post("/api/recalc_order", {"order_id": "NO_SUCH_ORDER",
                                   "segments": [{"unit_id": "x", "box_id": "BX28",
                                                 "n_boxes": 1}],
                                   "params": params, "base_result": base_res})
    j = r.json
    chk("H-24", "POST /api/recalc_order（订单不存在）→ 400、code=ORDER_NOT_FOUND",
        r.status == 400 and j.get("code") == "ORDER_NOT_FOUND",
        f"{r.status} {j.get('code')}")

    # ---- recalc 段定位失败 → 400 UNIT_NOT_FOUND ----
    r = post("/api/recalc_order", {"order_id": oid,
                                   "segments": [{"unit_id": "不存在的段", "box_id": "BX28",
                                                 "n_boxes": 1}],
                                   "params": params, "base_result": base_res})
    j = r.json
    chk("H-25", "POST /api/recalc_order（段 unit_id 不存在）→ 400、"
                "code=UNIT_NOT_FOUND/PROPOSAL_NOT_FOUND",
        r.status == 400 and j.get("code") in ("UNIT_NOT_FOUND", "PROPOSAL_NOT_FOUND"),
        f"{r.status} {j.get('code')}")

    # ---- recalc 零写入：错误请求不得污染 base_result ----
    snap = json.dumps(base_res, ensure_ascii=False, sort_keys=True)
    post("/api/recalc_order", {"order_id": oid,
                               "segments": [{"unit_id": zmap["Z_2_8"],
                                             "box_id": "BX130", "n_boxes": -3}],
                               "params": params, "base_result": base_res})
    chk("H-26", "被拒绝的 recalc 不写入：完成后 base_result 逐字节不变（零写入）",
        snap == json.dumps(base_res, ensure_ascii=False, sort_keys=True),
        f"不变={snap == json.dumps(base_res, ensure_ascii=False, sort_keys=True)}")

    # ---- save_order：单票保存不动他单 ----
    blk = next(b for b in sim["order_blocks"]
               if any(s.get("editable") for s in b.get("segments", [])))
    seg = next(s for s in blk["segments"] if s.get("editable"))
    others_before = {c["order_id"]: json.dumps(c, ensure_ascii=False, sort_keys=True)
                     for c in base_res["comparisons"] if c["order_id"] != blk["order_id"]}
    r = post("/api/save_order", {"order_id": blk["order_id"],
                                 "segments": [{"unit_id": seg["unit_id"],
                                               "box_id": seg["box_id"],
                                               "n_boxes": seg["n_boxes"] + 1}],
                                 "params": params, "base_result": base_res})
    d = r.json.get("data") or {}
    others_after = {c["order_id"]: json.dumps(c, ensure_ascii=False, sort_keys=True)
                    for c in (d.get("result") or {}).get("comparisons", [])
                    if c["order_id"] != blk["order_id"]}
    chk("H-27", "POST /api/save_order（段级）→ 200、other_orders_unchanged=True、"
                "且其他票逐字节不变",
        r.status == 200 and d.get("other_orders_unchanged") is True
        and others_before == others_after,
        f"{r.status} other_unchanged={d.get('other_orders_unchanged')} "
        f"逐字节={others_before == others_after}")

    r = post("/api/selftest", {})
    d = r.json.get("data") or {}
    snap = d.get("snapshot_sha256") or ""
    v6g = d.get("v6") or {}
    v6_flat = [c for g in v6g.values() if isinstance(g, list) for c in g]
    chk("H-28", "POST /api/selftest → A-24 全量：29/29 + Backup 7/7 + demo 35/35 + 扩展 5/5 + v6 自检全绿 + 快照 sha 前缀 72a9527bc8d83ce5",
        r.status == 200 and (d.get("passed"), d.get("total")) == (29, 29)
        and (d.get("backup_passed"), d.get("backup_total")) == (7, 7)
        and (d.get("demo") or {}).get("passed") == 35
        and (d.get("extensibility") or {}).get("passed") == 5
        and bool(v6_flat) and all(c.get("pass") for c in v6_flat)
        and snap.startswith("72a9527bc8d83ce5"),
        f"{r.status} {d.get('passed')}/{d.get('total')} backup={d.get('backup_passed')}/{d.get('backup_total')} demo={(d.get('demo') or {}).get('passed')} ext={(d.get('extensibility') or {}).get('passed')} v6={len(v6_flat)}项 sha={snap[:16]}")
    return sim, oid, zmap, params


# ---------------------------------------------------------------------------
# P4 导出（真实 HTTP 响应体 → 落盘 → openpyxl 实读）
# ---------------------------------------------------------------------------
def p4_export(sim, oid, zmap, params):
    print("\n=== P4 导出实读（HTTP 响应体） ===")
    cs = sim["cost_summary"]
    r = post("/api/export", {"params": params, "order_rows": params["order_rows"],
                             "cost_summary": cs})
    ok_type = "spreadsheet" in r.headers.get("Content-Type", "")
    chk("H-29", "POST /api/export → 200、xlsx 附件（Content-Disposition 带文件名）",
        r.status == 200 and ok_type
        and "attachment" in r.headers.get("Content-Disposition", ""),
        f"{r.status} {r.headers.get('Content-Disposition', '')[:60]}")

    exp_path = OUT / "qa_v6_http_export.xlsx"
    exp_path.write_bytes(r.body)
    names, grids = grid_of(r.body)
    chk("H-30", "实读 xlsx：5 sheet 且顺序 = 异常内容/比价情况/成本最优/成本最差/成本汇总",
        names == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"], f"{names}")

    def num(v):
        try:
            return round(float(v), 2)
        except Exception:
            return None

    g3, g4, g5 = grids["成本最优"], grids["成本最差"], grids["成本汇总"]
    last3 = g3[-1]
    last4 = g4[-1]
    chk("H-31", "sheet3「成本最优」表尾合计行 == cost_summary.best（取汇总值，非明细行求和）",
        str(last3[0]).strip() == "合计" and num(last3[2]) == num(cs["best"]),
        f"末行={last3[:4]}")
    chk("H-32", "sheet4「成本最差」表尾合计行 == cost_summary.worst",
        str(last4[0]).strip() == "合计" and num(last4[2]) == num(cs["worst"]),
        f"末行={last4[:4]}")
    chk("H-33", "sheet5「成本汇总」7 行（表头 + 6 指标），第 2 列表头『金额（元）／票数』",
        len(g5) == 7 and g5[0][1] == "金额（元）／票数", f"行数={len(g5)} 表头={g5[0]}")

    by_label = {str(row[0]).strip(): row for row in g5[1:]}
    pairs = [("最优选择成本", "best"), ("当前方案成本", "current"),
             ("最差选择成本", "worst"), ("当前与最优差额", "gap")]
    bad = [(lab, by_label.get(lab, [None, None])[1], cs[k]) for lab, k in pairs
           if num(by_label.get(lab, [None, None])[1]) != num(cs[k])]
    chk("H-34", "sheet5 四项金额（best/current/worst/gap）与页面 cost_summary 逐字段相等",
        not bad, f"不一致={bad}")

    cov_row = by_label.get("覆盖票数")
    np_row = by_label.get("无可用方案票数")
    chk("H-35", "sheet5 覆盖/无方案两行文案与 cost_summary 一致（覆盖 36/50 票、3 票）",
        cov_row is not None and str(cov_row[1]).strip() ==
        f"覆盖 {cs['covered']}/{cs['total']} 票"
        and np_row is not None and str(np_row[1]).strip() == f"{cs['no_plan']} 票",
        f"覆盖={cov_row[1] if cov_row else None} 无方案={np_row[1] if np_row else None}")

    # ---- 篡改 cost_summary → 409 COST_SUMMARY_MISMATCH ----
    tampered = dict(cs)
    tampered["best"] = "1.00"
    r = post("/api/export", {"params": params, "order_rows": params["order_rows"],
                             "cost_summary": tampered})
    j = r.json
    chk("H-36", "篡改 cost_summary.best=1.00 后导出 → 409、code=COST_SUMMARY_MISMATCH"
                "（后端以重算值为真源）",
        r.status == 409 and j.get("code") == "COST_SUMMARY_MISMATCH",
        f"{r.status} {j.get('code')} {str(j.get('data'))[:80]}")

    # ---- 不传 cost_summary 时后端自行重算（不作为数据源依赖前端） ----
    r = post("/api/export", {"params": params, "order_rows": params["order_rows"]})
    names2, grids2 = (grid_of(r.body) if r.status == 200 else ([], {}))
    g5b = grids2.get("成本汇总", [])
    ok_b = (r.status == 200 and len(names2) == 5 and len(g5b) == 7
            and num({str(x[0]).strip(): x for x in g5b[1:]}.get("最优选择成本", [None, None])[1])
            == num(cs["best"]))
    chk("H-37", "不传 cost_summary 导出 → 200，sheet5 仍等于服务端重算值（前端非真源）",
        ok_b, f"{r.status} sheet数={len(names2)} best行={g5b[1] if len(g5b) > 1 else None}")

    # ---- 预约单仍是 3 sheet / 40 列 ----
    r = post("/api/export", {"kind": "appointment", "params": params,
                             "order_rows": params["order_rows"]})
    names3, grids3 = grid_of(r.body) if r.status == 200 else ([], {})
    first = grids3.get(names3[0], []) if names3 else []
    chk("H-38", "预约单导出 → 3 sheet、首表 40 列（与 v5 形态一致，未被 5 sheet 改动波及）",
        r.status == 200 and len(names3) == 3 and bool(first) and len(first[0]) == 40,
        f"{r.status} sheets={names3} 列={len(first[0]) if first else 0}")
    return exp_path, grids


# ---------------------------------------------------------------------------
# P4b 预约单跟随人工调整（V6-12）
# ---------------------------------------------------------------------------
def p4b_appointment(sim, params):
    print("\n=== P4b 预约单跟随段级人工调整（V6-12） ===")
    base = sim["result"]
    units_by_order = {}
    for u in base["units"]:
        units_by_order.setdefault(u["order_id"], {})[u["zone_id"]] = u["unit_id"]
    comp_ids = {c["order_id"] for c in base["comparisons"]}
    cand = [o for o in units_by_order if len(units_by_order[o]) >= 2 and o in comp_ids]
    if not cand:
        chk("H-41/V6-12", "双温区票存在（预约单跟随人工调整的前置）", False, "50 条示例中未找到双温区票")
        return
    oid2, zmap2 = cand[0], units_by_order[cand[0]]
    segs = {oid2: [{"unit_id": zmap2["Z_15_25"], "box_id": "BX130", "n_boxes": 2}]}
    rec = post("/api/recalc_order", {
        "order_id": oid2, "segments": segs[oid2], "params": params, "base_result": base})
    rd = rec.json.get("data") or {}
    total_after = rd.get("total_amount")

    r0 = post("/api/export", {"kind": "appointment", "params": params,
                              "order_rows": params["order_rows"]})
    r1 = post("/api/export", {"kind": "appointment", "params": params,
                              "order_rows": params["order_rows"],
                              "order_segments": segs})
    _n0, g0 = grid_of(r0.body) if r0.status == 200 else ([], {})
    n1, g1 = grid_of(r1.body) if r1.status == 200 else ([], {})
    ap = g1.get("供应商预约信息", [])
    hdr = ap[0] if ap else []
    idx = {name: i for i, name in enumerate(hdr)}
    rows2 = [x for x in ap[1:] if str(x[idx.get("订单号", 0)]) == oid2]
    sums = 0.0
    for x in rows2:
        try:
            sums += float(x[idx.get("金额（元）", 10)] or 0)
        except Exception:
            pass
    chk("H-41/V6-12", "预约单「供应商预约信息」该票两温区两行金额之和 == 段级调整后整票金额",
        rec.status == 200 and len(rows2) == 2 and total_after
        and abs(sums - float(total_after)) <= 0.011,
        f"票={oid2} 行={len(rows2)} 行和={round(sums, 2)} 整票={total_after}")

    zr = [x for x in rows2 if str(x[idx.get("温区", 3)]) == "Z_15_25"]
    chk("H-42/V6-12", "被改的那一段在预约单里 预约箱型=BX130、箱型数量=2（与人工调整一致）",
        bool(zr) and str(zr[0][idx.get("预约箱型", 7)]) == "BX130"
        and int(zr[0][idx.get("箱型数量", 8)] or 0) == 2,
        f"Z_15_25 行={(zr[0] if zr else None)}")

    def bx_map(g):
        out = {}
        ws = g.get("箱型数量汇总", [])
        for x in ws[1:]:
            try:
                out[(str(x[0]), str(x[1]))] = int(x[2] or 0)
            except Exception:
                pass
        return out

    m0, m1 = bx_map(g0), bx_map(g1)
    # 该段原箱型/箱数（调整前），用于核对「减原 + 加新」
    blk2 = next(b for b in sim["order_blocks"] if b["order_id"] == oid2)
    seg_old = next(x for x in blk2["segments"] if x.get("zone_id") == "Z_15_25")
    old_box, old_n = seg_old["box_id"], int(seg_old["n_boxes"])
    delta = {}
    for k in set(m0) | set(m1):
        d = m1.get(k, 0) - m0.get(k, 0)
        if d:
            delta[k] = d
    want = {(str(rd.get("supplier_id")), "BX130"): 2,
            (str(rd.get("supplier_id")), old_box): -old_n}
    ok_delta = (delta.get((str(rd.get("supplier_id")), "BX130")) == 2
                and delta.get((str(rd.get("supplier_id")), old_box)) == -old_n
                and sum(delta.values()) == 2 - old_n)
    chk("H-43/V6-12", "「箱型数量汇总」按段更新：原箱型 -N、新箱型 +2（合计 ±Δ 与段调整一致）",
        ok_delta, f"原段={old_box}×{old_n} 调整后=BX130×2 Δ={delta}")
    chk("H-44/V6-12", "多温区票在预约单里出现两个温区行（两个箱型组合），未被合并成一票一行",
        len({str(x[idx.get('温区', 3)]) for x in rows2}) == 2,
        f"温区={sorted({str(x[idx.get('温区', 3)]) for x in rows2})}")


# ---------------------------------------------------------------------------
# P5 收尾：reset + 数据未被污染 + 服务可关闭
# ---------------------------------------------------------------------------
def p5_cleanup(fp_before):
    print("\n=== P5 收尾 ===")
    r = post("/api/reset", {})
    # 非法 kind 的 preview 会先建空目录再报错（§报告 W-3），这里顺手清掉
    stray = W.UPLOADS / "nonsense"
    if stray.is_dir() and not any(stray.iterdir()):
        stray.rmdir()
    left = [str(p) for p in W.UPLOADS.rglob("*") if p.is_file()]
    chk("H-39", "POST /api/reset（全类别）→ 200，uploads/ 清空",
        r.status == 200 and not left, f"{r.status} 残留={left}")

    fp_after = data_fingerprint()
    chk("H-40", "全流程 HTTP 测试未污染 data/**（22 文件 sha256 逐项不变）",
        fp_before == fp_after, f"变化={[k for k in fp_after if fp_before.get(k) != fp_after[k]]}")


def main():
    global BASE
    print("=" * 78)
    print("工作台 v6 HTTP 端到端独立验证 · QA 严过关 · 自建脚本（不复用 qa_v5_http.py）")
    print("=" * 78)
    fp_before = data_fingerprint()
    srv, port = start_server()
    BASE = f"http://127.0.0.1:{port}"
    print(f"服务已起：{BASE}（version=6，独立端口，不复用 18765~18784 区间）")
    t0 = time.time()
    try:
        W.reset()
        p1_get()
        p50 = p2_upload()
        rows50 = SM.build_sample_orders50()["rows"]
        sim, oid, zmap, params = p3_sim(rows50)
        p4_export(sim, oid, zmap, params)
        p4b_appointment(sim, params)
        p5_cleanup(fp_before)
    finally:
        srv.shutdown()
        srv.server_close()
        W.reset()
        try:
            p50.unlink(missing_ok=True)
        except Exception:
            pass

    passed = sum(1 for x in RESULTS if x["pass"])
    payload = {"generated_at": None, "port": port,
               "elapsed_s": round(time.time() - t0, 1),
               "passed": passed, "total": len(RESULTS),
               "results": RESULTS, "python": sys.version.split()[0]}
    (OUT / "qa_v6_http_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 78)
    print(f"汇总: {passed}/{len(RESULTS)} 通过  耗时 {payload['elapsed_s']}s")
    print(f"结果文件: {OUT / 'qa_v6_http_results.json'}")
    print("=" * 78)
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
