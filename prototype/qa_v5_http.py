# -*- coding: utf-8 -*-
"""工作台 v5 HTTP 端到端独立验证（QA 严过关，E10 + E7 的 HTTP 实读复核）。

第 2 轮（最后一轮）：自行启动独立端口的 workbench.py --no-browser
（不复用任何既有服务端口，尤其不复用 18765 的外部 v4 服务），
用标准库 urllib 走全部端点；新增 Bug#1 修复的 HTTP 层拒绝验证；
结束后调 /api/reset 清空 uploads/ 并终止服务。
结果单独落盘 qa_v5_http_round2_results.json，不覆盖第 1 轮记录。
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)
DOWNLOADS = Path("C:/Users/Songj/Downloads")
REAL_ORDER = Path("C:/Users/Songj/Nutstore/1/信达生物/箱型推荐工具/发货订单原始格式.xlsx")
PORTS = range(18765, 18785)
RESULTS = []


def chk(cid, name, cond, detail=""):
    RESULTS.append({"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)})
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def probe(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.loads(r.read()).get("data", {}).get("version")
    except Exception:
        return None


def start_server():
    before = {p: probe(p) for p in PORTS}
    log = open(OUT / "qa_v5_server_round2.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "workbench.py", "--no-browser"],
                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    port = None
    for _ in range(80):
        for p in PORTS:
            v = probe(p)
            if v == 5 and before.get(p) != 5:
                port = p
                break
        if port:
            break
        time.sleep(0.2)
    return proc, port, before, log


def request(method, path, body=None, base=""):
    url = base + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def jbody(raw):
    return json.loads(raw.decode("utf-8"))


def main():
    print("=" * 78)
    print("工作台 v5 HTTP 端到端独立验证 · 独立端口 · QA 严过关 · 第 2 轮（最后一轮）")
    print("=" * 78)
    # 固化第 1 轮 HTTP 结果作为基线（首次运行时复制，重跑不覆盖）
    r1base = OUT / "qa_v5_http_round1_baseline.json"
    if not r1base.exists() and (OUT / "qa_v5_http_results.json").exists():
        r1base.write_bytes((OUT / "qa_v5_http_results.json").read_bytes())
    proc, port, before, log = start_server()
    if not port:
        proc.terminate()
        log.close()
        raise SystemExit("未能启动独立服务或找到新端口")
    base = f"http://127.0.0.1:{port}"
    already = [p for p, v in before.items() if v == 5]
    chk("E10-0", "服务在独立端口启动（不复用任何既有 v5 服务）",
        True, f"本次端口={port}；启动前已存在 v5 服务端口={already}；"
              f"服务日志={OUT / 'qa_v5_server_round2.log'}")
    try:
        # 1) ping
        st, raw, _ = request("GET", "/api/ping", base=base)
        j = jbody(raw)
        chk("E10-1", "GET /api/ping 返回 version=5",
            st == 200 and j.get("ok") and j["data"]["version"] == 5,
            f"status={st} data={j.get('data')}")
        # 2) state
        st, raw, _ = request("GET", "/api/state", base=base)
        state = jbody(raw)["data"]
        chk("E10-2", "GET /api/state 顶层含 lines / defaults（无 T 输入）",
            st == 200 and "lines" in state and "datasets" in state
            and set(state["defaults"]) == {"default_origin_city", "alpha"}
            and state["lines"]["columns_count"] == 35,
            f"defaults={state['defaults']}；suppliers={state['suppliers']}；"
            f"lines.columns_count={state['lines']['columns_count']}")
        # 3) 四类 + 订单模板
        kinds = ["quotes", "geo", "pv", "cap", "lines"]
        tpl_ok, tpl_info = True, {}
        import openpyxl
        for k in kinds:
            st, raw, _ = request("GET", "/api/template?kind=" + k, base=base)
            if st != 200:
                tpl_ok = False
                tpl_info[k] = f"status={st}"
                continue
            p = OUT / f"qa_http_template_{k}.xlsx"
            p.write_bytes(raw)
            wb = openpyxl.load_workbook(p)
            hdr = [c.value for c in wb.worksheets[0][1]]
            tpl_info[k] = {"sheets": wb.sheetnames, "cols": len(hdr)}
            if len(hdr) != {"quotes": 12, "geo": 8, "pv": 10, "cap": 5, "lines": 35}[k]:
                tpl_ok = False
        chk("E10-3", "GET /api/template 四类 + 订单模板均返回可打开 xlsx（12/8/10/5/35 列）",
            tpl_ok, json.dumps(tpl_info, ensure_ascii=False))
        # 4) preview
        st, raw, _ = request("GET", "/api/preview?kind=geo&alpha=0.80", base=base)
        pv = jbody(raw)["data"]
        chk("E10-4", "GET /api/preview 箱型追加只读有效容积列（α=0.80）",
            st == 200 and any("有效容积" in str(c) for c in pv["columns"])
            and pv.get("alpha") == "0.80",
            f"columns={pv['columns']}；alpha={pv.get('alpha')}")
        # 5) sample_orders
        st, raw, _ = request("GET", "/api/sample_orders", base=base)
        so = jbody(raw)["data"]
        chk("E10-5", "GET /api/sample_orders 返回 35 列示例订单",
            st == 200 and len(so) == 3 and len(so[0]) == 35,
            f"行数={len(so)}；列数={len(so[0])}")
        # 6) parse_order 真实附件
        st, raw, _ = request("POST", "/api/parse_order",
                             {"filename": REAL_ORDER.name, "content_b64": b64(REAL_ORDER)}, base)
        po = jbody(raw)["data"]
        chk("E10-6", "POST /api/parse_order 真实附件 82 行 → 35 列 / old34 / Backup 拆列",
            st == 200 and len(po["rows"]) == 82 and po["columns_count"] == 35
            and po["header_mode"] == "old34",
            f"status={st} 行数={len(po['rows'])} 列数={po['columns_count']} "
            f"mode={po['header_mode']} 待复核行={po['need_review_rows']}")
        # 7) simulate（示例订单）
        params = {"alpha": "0.80", "order_rows": so}
        st, raw, _ = request("POST", "/api/simulate", params, base)
        sim = jbody(raw)["data"]
        ncmp = len(sim["result"]["comparisons"])
        chk("E10-7", "POST /api/simulate 返回比价结果与 batch.alpha",
            st == 200 and ncmp > 0 and sim["result"]["batch"]["alpha"] == "0.80"
            and sim["result"]["batch"]["load_threshold_T"] == "0.50",
            f"status={st} 订单数={ncmp} alpha={sim['result']['batch']['alpha']} "
            f"T={sim['result']['batch']['load_threshold_T']}")
        # 8) save_order
        oid = sim["result"]["comparisons"][0]["order_id"]
        st, raw, _ = request("POST", "/api/save_order",
                             {"order_id": oid, "box_id": "BX56", "n_boxes": 2,
                              "params": params, "base_result": sim["result"]}, base)
        sv = jbody(raw)["data"]
        chk("E10-8", "POST /api/save_order 只重算该订单、other_orders_unchanged=true",
            st == 200 and sv["other_orders_unchanged"] and sv["manually_adjusted"],
            f"status={st} amount={sv['amount']} 其他订单不变={sv['other_orders_unchanged']}")
        # 9) selftest
        st, raw, _ = request("POST", "/api/selftest", {}, base)
        sf = jbody(raw)["data"]
        chk("E10-9", "POST /api/selftest 返回 29/29 + Backup 7/7 + 35/35 + 5/5",
            st == 200 and sf["passed"] == 29 and sf["backup_passed"] == 7
            and sf["demo"]["passed"] == 35 and sf["extensibility"]["passed"] == 5
            and sf["snapshot_sha256"] ==
            "72a9527bc8d83ce5ad61cb0918b16ee215bd9a1f6725e79bf805c68cfef5d730",
            f"status={st} passed={sf['passed']}/{sf['total']} backup={sf['backup_passed']}/"
            f"{sf['backup_total']} demo={sf['demo']} ext={sf['extensibility']} "
            f"snap={sf['snapshot_sha256'][:16]}")
        # 10) export 两种 + openpyxl 实读（E7 HTTP 复核）
        # 构造含前导零的 3 行同订单，触发合并
        rows = []
        for sap in ["CN05-IBI363010", "CN04-IBI363019", "CN04-IBI363020"]:
            r = {c: "" for c in so[0]}
            r.update({
                "提交人": "QA", "方案编号": "P001", "中心编号（如：01， 02）": "001",
                "物流部审核修改项": "无", "收货中心SAP编号": "0010000709",
                "药物名称": "测试药", "药物SAP编码": sap, "运输温区": "2-8℃",
                "最小包装单位": "盒", "数量（不拆盒发货，单只产品请注意数量）": "5",
                "医院所在城市": "北京", "医院名称": "QA医院", "医院地址": "地址",
                "第一收货人（收货人名字）": "测试", "第一收货人电话": "0013800000000",
                "Backup收货人": "备用", "Backup联系方式": "13900000000",
                "申请单附件（需上传已批准版本--PDF）": "a.pdf",
                "医院是否要求药物编码连号": "否", "医院对药物效期要求": "无",
                "提交时间": "2026-12-07", "更新时间": "2026-12-07",
                "创建人": "QA", "创建人.部门": "质量部", "创建人.部门树": "总部",
                "创建人.直属上级": "主管", "创建人.职位": "工程师",
                "创建人.邮箱": "qa@test", "更新人": "QA", "唯一值": "QA001", "父记录": "QA",
                "指定包装批次（AP开头）": "AP1",
                "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）": "8201",
                "到货时间": "2026-12-09", "特殊要求（无特殊要求就不填）": "无",
            })
            rows.append(r)
        ep = {"alpha": "0.80", "order_rows": rows}
        blobs = {}
        for kind, fname in (("result", "qa_http_result.xlsx"),
                            ("appointment", "qa_http_appointment.xlsx")):
            st, raw, hdrs = request("POST", "/api/export",
                                    {"kind": kind, "params": ep, "order_rows": rows,
                                     "anomaly_edits": {}}, base)
            p = OUT / fname
            p.write_bytes(raw)
            blobs[kind] = p
            chk(f"E10-10-{kind}", f"POST /api/export kind={kind} 产出 xlsx",
                st == 200 and raw[:2] == b"PK" and p.stat().st_size > 1000,
                f"status={st} size={p.stat().st_size} "
                f"Content-Disposition={hdrs.get('Content-Disposition')}")
        wb_r = openpyxl.load_workbook(blobs["result"])
        wb_a = openpyxl.load_workbook(blobs["appointment"])
        chk("E10-11", "导出实读：结果 4 sheet / 预约单 3 sheet 名称数量正确",
            wb_r.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差"]
            and wb_a.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"],
            f"result={wb_r.sheetnames}；appointment={wb_a.sheetnames}")
        ws = wb_a["原订单推荐信息"]
        hdr = [c.value for c in ws[1]]
        merged_cols = sorted({rng.min_col for rng in ws.merged_cells.ranges})
        zeros = {f"第{c}列": (ws.cell(2, c).value, type(ws.cell(2, c).value).__name__)
                 for c in (3, 5, 19)}
        chk("E10-12", "导出实读：40 列表头 / Backup 20,21 / 合并首1末40共33列 / 前导零",
            len(hdr) == 40 and hdr[19] == "Backup收货人"
            and hdr[20] == "Backup联系方式"
            and merged_cols and merged_cols[0] == 1 and merged_cols[-1] == 40
            and len(merged_cols) == 33
            and zeros["第3列"] == ("001", "str")
            and zeros["第5列"] == ("0010000709", "str")
            and zeros["第19列"] == ("0013800000000", "str"),
            f"列数={len(hdr)}；Backup={hdr[19]}/{hdr[20]}；合并列数={len(merged_cols)} "
            f"首={merged_cols[0] if merged_cols else None} 末={merged_cols[-1] if merged_cols else None}；"
            f"前导零={zeros}")
        hdr_r = [c.value for c in wb_r["异常内容"][1]]
        chk("E10-13", "导出实读：异常内容含「需要更改的内容 / 处理说明 / 容量来源」中文列",
            all(x in hdr_r for x in ("需要更改的内容", "处理说明", "容量来源")),
            f"表头={hdr_r}")
        # 11) upload / upload_batch
        q = DOWNLOADS / "供应商报价模板.xlsx"
        st, raw, _ = request("POST", "/api/upload",
                             {"kind": "quotes", "filename": q.name,
                              "content_b64": b64(q)}, base)
        up = jbody(raw)["data"]
        chk("E10-14", "POST /api/upload 12 列报价通过校验",
            st == 200 and up["file"]["header_ok"],
            f"status={st} file={up['file']}")
        st, raw, _ = request("POST", "/api/upload_batch",
                             {"kind": "quotes", "files": [
                                 {"filename": q.name, "content_b64": b64(q)}]}, base)
        ub = jbody(raw)["data"]
        chk("E10-15", "POST /api/upload_batch 批量上传成功",
            st == 200 and len(ub["files"]) == 1 and ub["files"][0]["header_ok"],
            f"status={st} files={ub['files']}")
        # 11b) 第 2 轮新增：Bug#1 修复在 HTTP 层的实测（不是只看源码）
        geo_old = DOWNLOADS / "箱型规格模板.xlsx"
        st, raw, _ = request("POST", "/api/upload",
                             {"kind": "geo", "filename": geo_old.name,
                              "content_b64": b64(geo_old)}, base)
        err_u = jbody(raw).get("error", "")
        chk("R2-H1", "POST /api/upload 旧 10 列箱型附件返回 HTTP 400 + 中文指引（Bug#1 关闭）",
            st == 400 and all(k in err_u for k in
                              ("8 列模板", "参数设置页", "不再接收", "下载最新模板"))
            and "容积折减系数" in err_u and "有效容积" in err_u,
            f"status={st}；error={err_u}")
        st, raw, _ = request("POST", "/api/upload_batch",
                             {"kind": "geo", "files": [
                                 {"filename": geo_old.name,
                                  "content_b64": b64(geo_old)}]}, base)
        err_b = jbody(raw).get("error", "")
        chk("R2-H2", "POST /api/upload_batch 旧 10 列箱型附件同样 400 + 中文指引",
            st == 400 and "8 列模板" in err_b and "不再接收" in err_b,
            f"status={st}；error={err_b}")
        # 拒绝的隔离性：内置四类样本仍全绿、工作台下载的 8 列模板仍可正常上传
        st_t, raw_t, _ = request("GET", "/api/template?kind=geo", base=base)
        tpl_b64 = base64.b64encode(raw_t).decode("ascii")
        st, raw, _ = request("POST", "/api/upload",
                             {"kind": "geo", "filename": "v5_8col.xlsx",
                              "content_b64": tpl_b64}, base)
        ok8 = st == 200 and jbody(raw).get("data", {}).get("file", {}).get("header_ok")
        st_s, raw_s, _ = request("GET", "/api/state", base=base)
        flags = {k: v["header_ok"] for k, v in
                 jbody(raw_s)["data"]["datasets"].items()}
        chk("R2-H3", "拒绝不影响隔离性：8 列模板仍可上传、内置四类样本全绿",
            bool(ok8) and st_t == 200 and flags ==
            {"quotes": True, "geo": True, "pv": True, "cap": True},
            f"8列模板上传 header_ok={ok8}；template status={st_t}；state header_ok={flags}")
        # 12) 非法 α → 400 且错误为中文
        bad = {}
        for a in ["0", "1.5", "abc", "-0.1"]:
            st, raw, _ = request("POST", "/api/simulate",
                                 {"alpha": a, "order_rows": so}, base)
            err = jbody(raw).get("error", "")
            bad[a] = {"status": st, "error": err}
        ok_bad = all(v["status"] == 400 and "箱型容积折减系数" in v["error"]
                     for v in bad.values())
        chk("E10-16", "非法 α（0 / 1.5 / abc / -0.1）均返回 400 且错误为中文",
            ok_bad, json.dumps(bad, ensure_ascii=False))
        # 附：preview 对非法 α 为宽松回退（记录事实，不算失败）
        st, raw, _ = request("GET", "/api/preview?kind=geo&alpha=0", base=base)
        pv0 = jbody(raw)["data"]
        chk("E10-17", "（口径边界）/api/preview 非法 α 静默回退默认 0.80（非阻断只读预览）",
            st == 200 and pv0.get("alpha") == "0.80",
            f"status={st} alpha={pv0.get('alpha')}（模拟/导出入口仍严格 400，见 E10-16）")
        # 13) reset 清空
        st, raw, _ = request("POST", "/api/reset", {}, base)
        rst = jbody(raw)["data"]
        left = [str(p) for p in (ROOT / "uploads").rglob("*")
                if p.is_file() and not p.name.startswith("_pending_")]
        chk("E10-18", "POST /api/reset 清空 uploads/，交付时保持干净",
            st == 200 and not left, f"status={st}；残留文件={left}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        log.close()
        baseline = [r for r in RESULTS if not r["id"].startswith("R2-")]
        r2 = [r for r in RESULTS if r["id"].startswith("R2-")]
        payload = {"round": 2, "port": base.rsplit(":", 1)[-1],
                   "generated_at": datetime.now().isoformat(),
                   "results": RESULTS,
                   "baseline_pass": sum(1 for r in baseline if r["pass"]),
                   "baseline_total": len(baseline),
                   "r2_pass": sum(1 for r in r2 if r["pass"]),
                   "r2_total": len(r2)}
        (OUT / "qa_v5_http_round2_results.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        p = sum(1 for r in RESULTS if r["pass"])
        print("\n" + "=" * 78)
        print(f"HTTP 汇总: {p}/{len(RESULTS)} 通过"
              f"（基线 {payload['baseline_pass']}/{payload['baseline_total']}，"
              f"R2 新增 {payload['r2_pass']}/{payload['r2_total']}）；端口 {base}")
        for r in RESULTS:
            if not r["pass"]:
                print(f"  [FAIL] {r['id']} {r['name']} :: {r['detail']}")
        print(f"结果文件: {OUT / 'qa_v5_http_round2_results.json'}")
        print("=" * 78)


if __name__ == "__main__":
    main()
