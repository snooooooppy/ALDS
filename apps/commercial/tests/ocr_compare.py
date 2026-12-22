"""P10.1 dev-only benchmark. Execute each engine offline in its own disposable container."""

import argparse
import base64
import json
import math
import os
import resource
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter

ENGINES = ("legacy", "chinese", "small", "medium", "paddle")
BASE = Path("/bench")
MODELS = BASE / "models"


def configure(engine):
    if engine in ("legacy", "chinese"):
        lang = "chi_sim+eng" if engine == "legacy" else "chi_sim"

        def read(image):
            return subprocess.check_output(
                ["tesseract", "stdin", "stdout", "-l", lang, "--psm", "6"],
                input=image,
                timeout=25,
            ).decode()

        return read

    sys.path.insert(0, str(BASE / "libs"))
    import cv2
    from rapidocr import EngineType, ModelType, RapidOCR

    cv2.setNumThreads(1)
    params = {
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 1280,
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.paddle.cpu_math_library_num_threads": 2,
    }
    if engine != "small":
        params["Rec.model_type"] = ModelType.MEDIUM
    if engine == "medium":
        params["Rec.model_path"] = str(MODELS / "PP-OCRv6_rec_medium.onnx")
    elif engine == "paddle":
        for stage, name in (("Det", "det_small"), ("Rec", "rec_medium")):
            params[f"{stage}.engine_type"] = EngineType.PADDLE
            params[f"{stage}.model_dir"] = str(MODELS / f"PP-OCRv6_{name}")
        params["Rec.rec_keys_path"] = str(MODELS / "PP-OCRv6_rec_medium/ppocrv6_dict.txt")
    model = RapidOCR(params=params)

    def recognize(image):
        result = model(image)
        if not result.txts:
            return ""
        # D01 is horizontal. Join blocks on the same line without repairing OCR errors.
        lines = []
        for box, text in zip(result.boxes, result.txts, strict=True):
            y = box[:, 1]
            center = float(y.mean())
            if not lines or abs(center - lines[-1][0]) > (y.max() - y.min()) * 0.5:
                lines.append((center, []))
            lines[-1][1].append((float(box[:, 0].min()), text))
        return "\n".join(" ".join(t for _, t in sorted(line)) for _, line in lines)

    return recognize


def worker(engine, rounds):
    from commercial.intake import carton_total, page_rows

    pages = {}
    for name, data in json.load(sys.stdin).items():
        pages[name] = subprocess.check_output(
            ["pdftoppm", "-singlefile", "-scale-to", "2400", "-png", "-"],
            input=base64.b64decode(data),
            timeout=25,
        )
    start = perf_counter()
    read = configure(engine)
    cold = None
    times = []
    observed = {}
    for i in range(rounds + 1):
        for name, page in pages.items():
            before = perf_counter()
            text = read(page)
            elapsed = perf_counter() - before
            if cold is None:
                cold = perf_counter() - start
            if i:
                times.append(elapsed)
            rows = page_rows(text, 1)
            for row in rows:
                row["cartons"] = carton_total(row)
                row.pop("原文", None)
            if observed.setdefault(name, rows) != rows:
                raise ValueError("Inconsistent results between runs")
    peak = Path("/sys/fs/cgroup/memory.peak")
    print(
        json.dumps(
            {
                "engine": engine,
                "cold_ms": round(cold * 1000),
                "pages": len(times),
                "median_ms": round(statistics.median(times) * 1000),
                "p95_ms": round(sorted(times)[math.ceil(len(times) * 0.95) - 1] * 1000),
                "peak_mib": round(int(peak.read_text()) / 2**20) if peak.exists() else None,
                "rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
                "rows": observed,
            }
        )
    )


def compare():
    from ocr_assets import prepare
    from test_ocr_baseline import sample, score

    parser = argparse.ArgumentParser()
    parser.add_argument("assets", type=Path)
    parser.add_argument("--image", default="alds-p2-commercial:p94-cy54")
    parser.add_argument("--engines", nargs="+", choices=ENGINES, default=ENGINES)
    parser.add_argument("--rounds", type=int, default=10, choices=range(1, 101))
    args = parser.parse_args()
    if set(args.engines) & {"small", "medium", "paddle"}:
        prepare(args.assets, args.engines)
    payload = json.dumps(
        {name: base64.b64encode(sample(name)).decode() for name in ("D01-scan", "D01-mixed")}
    )
    image = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", args.image], text=True
    ).strip()
    for engine in args.engines:
        command = [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--cap-drop=ALL",
            "--no-healthcheck",
            "--cpus=3",
            "--memory=4g",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=128m",
            "-e",
            "HOME=/tmp",
            "-e",
            "OMP_NUM_THREADS=1" if engine == "paddle" else "OMP_NUM_THREADS=2",
            "-e",
            "OPENBLAS_NUM_THREADS=1",
            "-v",
            f"{Path(__file__).resolve()}:/probe.py:ro",
        ]
        if engine not in ("legacy", "chinese"):
            for folder in ("libs", "models"):
                path = (args.assets / folder).resolve(strict=True)
                command.extend(["-v", f"{path}:/bench/{folder}:ro"])
        command.extend(
            ["-i", "--entrypoint", "python", image, "-B", "/probe.py", engine, str(args.rounds)]
        )
        output = subprocess.check_output(command, input=payload, text=True, timeout=300)
        report = json.loads(output.strip().splitlines()[-1])
        report["image"] = image
        report["scores"] = {k: score(k, v) for k, v in report["rows"].items()}
        print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if os.path.abspath(__file__) == "/probe.py":
        worker(sys.argv[1], int(sys.argv[2]))
    else:
        compare()
