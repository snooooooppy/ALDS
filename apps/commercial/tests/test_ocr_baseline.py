"""P10.0 synthetic baseline. Run directly to exercise an isolated local Docker image."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from commercial.intake import carton_total, page_rows

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "fixtures/ocr"
UAT = ROOT / "outputs/alds-uat-Mtl9/商业化物流首轮验收包/合成输入"
FILES = {
    "D01-text": (UAT, "2881c220e46b965fbcc711b2d08106a6bc156dd8964f7ec1504dd4c6d9587874"),
    "D01-scan": (UAT, "1928a2859af1a03f7a450578b2c6fe3d84f02810ed12f0af688df120d03aadf4"),
    "D01-mixed": (FIXTURES, "88cc3d17915f7bbd9654eb7b90044089a3209e8cd1f90b21cb30ed940f5e4d25"),
    "D02-scan": (FIXTURES, "810f517e11a3ed70865bf3279bbbcf040b6012e859681ea013b11c1f6e92ecc3"),
}
# One labelled detail per page. Keep all renderings of an order in the same split.
LABELS = {
    "D01": [("DEMO-01", "L201", "164", "盒")],
    "D02": [("000812", "B801", "8", "箱"), ("000821", "8B02", "18", "盒")],
}
FIELDS = ("物料编码", "批号", "数量", "单位")
PROBE = """
import json, sys, time
from commercial import intake
from commercial.intake import pdf, carton_total
if sys.argv[1] == "chi_sim":
    original_run = intake.run
    def chinese_only(*args):
        if args[0] == "tesseract":
            args = tuple("chi_sim" if arg == "chi_sim+eng" else arg for arg in args)
        return original_run(*args)
    intake.run = chinese_only
data = sys.stdin.buffer.read()
start = time.monotonic()
rows = pdf(data)
print(json.dumps([round(time.monotonic()-start, 3), [
    {**{k:r.get(k,"") for k in ("位置","物料编码","批号","数量","单位")},
     "cartons":carton_total(r)} for r in rows]]))
"""


def sample(name: str) -> bytes:
    folder, digest = FILES[name]
    data = (folder / f"{name}.pdf").read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected fixture content: {name}")
    return data


def score(name: str, rows: list[dict[str, str]]) -> dict[str, int]:
    expected = LABELS[name.split("-")[0]]
    result = dict(total=len(expected), found=0, sku=0, lot=0, pair=0, extra=0, unsafe=0)
    details = [r for r in rows if r.get("物料编码") or r.get("数量")]
    for page, (sku, lot, qty, unit) in enumerate(expected, 1):
        matches = [r for r in details if r["位置"].startswith(f"第{page}页 ")]
        if not matches:
            continue
        row = matches[0]
        result["found"] += 1
        result["sku"] += int(row["物料编码"] == sku)
        result["lot"] += int(row["批号"] == lot)
        result["pair"] += int((row["数量"], row["单位"]) == (qty, unit))
        result["unsafe"] += int(bool(row["cartons"]) and (unit != "箱" or row["cartons"] != qty))
    result["extra"] = len(details) - result["found"]
    return result


def test_fixture_integrity_and_page_labels() -> None:
    for name in FILES:
        assert sample(name).startswith(b"%PDF")
        for page, expected in enumerate(LABELS[name.split("-")[0]], 1):
            line = " ".join(f"{k}：{v}" for k, v in zip(FIELDS, expected, strict=True))
            (row,) = page_rows(line, page)
            assert tuple(row[k] for k in FIELDS) == expected
            assert carton_total(row) == (expected[2] if expected[3] == "箱" else "")


def test_incorrect_unit_and_missing_or_duplicate_details() -> None:
    (row,) = page_rows("物料编码：DEMO-01 批号：L201 数量：164 单位：B", 1)
    assert carton_total(row) == ""
    observed = {**row, "cartons": ""}
    assert score("D01-scan", [observed, observed]) == {
        "total": 1,
        "found": 1,
        "sku": 1,
        "lot": 1,
        "pair": 0,
        "extra": 1,
        "unsafe": 0,
    }
    assert score("D01-mixed", page_rows("TEST-021 / COPY", 1))["found"] == 0
    assert score("D02-scan", [])["total"] == 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="alds-p2-commercial:p94-cy54")
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--lang", choices=("legacy", "chi_sim"), default="legacy")
    parser.add_argument("--strict", action="store_true", help="Fail on any field error or omission")
    args = parser.parse_args()
    image = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", args.image], text=True
    ).strip()
    print(image, args.lang, args.split)
    failed = False
    for name in FILES:
        if name.startswith("D02-") != (args.split == "holdout"):
            continue
        command = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=64m",
            "--cpus=3",
            "--memory=4g",
            "--cap-drop=ALL",
            "--entrypoint",
            "python",
            image,
            "-c",
            PROBE,
            args.lang,
        ]
        seconds, rows = json.loads(subprocess.check_output(command, input=sample(name)))
        metrics = score(name, rows)
        print(name, seconds, metrics, rows)
        if metrics["unsafe"] or metrics["extra"]:
            failed = True
        if args.strict and any(
            metrics[k] != metrics["total"] for k in ("found", "sku", "lot", "pair")
        ):
            failed = True
    if failed:
        raise SystemExit("OCR baseline checks failed")
