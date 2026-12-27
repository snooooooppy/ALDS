"""Run inside the disposable commercial container. Only synthetic PDFs on stdin."""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

if os.getenv("COMMERCIAL_OCR_UAT") != "1":
    raise SystemExit("Requires the isolated OCR UAT stack")

if not __debug__:
    raise SystemExit("OCR smoke checks require Python assertions")
mode = os.getenv("COMMERCIAL_OCR_MODE", "legacy")
parser = argparse.ArgumentParser()
submission = parser.add_mutually_exclusive_group()
submission.add_argument("--direct", action="store_true")
submission.add_argument("--queue", action="store_true")
submission.add_argument("--saturate", action="store_true")
verification = parser.add_mutually_exclusive_group()
verification.add_argument("--text", action="store_true")
verification.add_argument("--failure", action="store_true")
args = parser.parse_args()
if mode not in ("legacy", "shadow", "rapid"):
    parser.error("Unknown COMMERCIAL_OCR_MODE")
if mode == "legacy" and any(vars(args).values()):
    parser.error("legacy mode only supports the PDF and Excel smoke check")
if args.direct != (mode == "rapid"):
    parser.error("Use --direct exactly when COMMERCIAL_OCR_MODE is rapid")
if args.queue and (args.failure or args.text):
    parser.error("--queue cancels all jobs and cannot verify a result")
data = sys.stdin.buffer.read()
if not data:
    raise SystemExit("Supply a synthetic PDF on stdin")

token = ""
sample = ""


def call(path, body=None, filename=None, method=None):
    headers = {"X-Commercial-Token": token}
    if filename:
        headers["Content-Type"] = "multipart/form-data; boundary=ocrprobe"
        body = (
            b'--ocrprobe\r\nContent-Disposition: form-data; name="file"; filename="'
            + filename.encode()
            + b'"\r\n\r\n'
            + body
            + b"\r\n--ocrprobe--\r\n"
        )
    if sample:
        path += ("&" if "?" in path else "?") + "sample_id=" + sample
    req = urllib.request.Request(
        "http://127.0.0.1:18765/api/v1/" + path, body, headers, method=method
    )
    with urllib.request.urlopen(req, timeout=40) as res:
        return (
            json.load(res) if res.headers.get_content_type() == "application/json" else res.read()
        )


token = call("workspace")["token"]
sample = call("sample", b"")["id"]
token = call("workspace")["token"]
assert call("sources", call("template?sample=true"), "sample.xlsx")["lines"]
source = {} if args.direct else call("sources", data, "scan.pdf")
if mode == "legacy":
    assert source["lines"]
    print("legacy PDF and Excel OK")
    sys.exit()
job = (
    call("ocr/import", data, "scan.pdf")
    if args.direct
    else call("ocr/jobs?sid=" + source["id"], b"")
)
start = time.monotonic()
if args.queue or args.saturate:
    assert call("ocr/jobs?sid=" + source["id"], b"") == job
    waiting = []
    for i in range(3):
        variant = call("sources", data + f"\n%{i}\n".encode(), "variant.pdf")
        try:
            item = call("ocr/jobs?sid=" + variant["id"], b"")
        except urllib.error.HTTPError as e:
            assert e.code == 429 and i == 2
        else:
            waiting.append(item["task"])
    assert len(waiting) == 2
    if args.saturate:
        print("submitted", flush=True)
        time.sleep(14)
    else:
        waiting.append(job["task"])
    for task in waiting:
        assert call("ocr/jobs/" + task, method="DELETE")["state"] == "cancelled"
        assert call("ocr/jobs/" + task)["pages"] == []
    if args.queue:
        print("dedup, full queue, active and queued cancellation OK")
        sys.exit()
else:
    print("submitted", flush=True)
while time.monotonic() - start < 210:
    result = call("ocr/jobs/" + job["task"])
    if result["state"] not in {"queued", "running", "saving"}:
        break
    time.sleep(0.25)
else:
    raise TimeoutError
if not args.direct:
    assert call("sources/" + source["id"]) == data
    assert call("sources", data, "scan.pdf") == source
if args.failure:
    assert result["state"] == "failed" and not result["pages"], result["state"]
else:
    assert result["state"] == "completed", (result["state"], result["error"])
    assert bool(result["baseline"]) == (job["mode"] == "shadow")
    assert result["total"] == result["done"] == len(result["pages"])
    routes = [p["route"] for p in result["pages"]]
    print(routes, result["lines"][0] if result["lines"] else result["warnings"])
    if args.text:
        assert set(routes) == {"text"}
    assert result["lines"]
    for row in result["lines"]:
        assert [row[k] for k in ("物料编码", "批号", "数量", "单位", "cartons")] == [
            "DEMO-01",
            "L201",
            "164",
            "盒",
            "",
        ]
    history = call(f"ocr/versions/{result['sid']}/{result['version']}")
    assert history["lines"] == result["lines"]
print(job["mode"], result["state"], result["done"], round(time.monotonic() - start, 2))
