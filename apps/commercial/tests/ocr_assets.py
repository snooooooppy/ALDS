"""Prepare P10.1 weights outside the repo. Offline comparison never calls the downloader."""

import argparse
import hashlib
import json
import tempfile
import urllib.request
from pathlib import Path

BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0"
MANIFEST = Path(__file__).parent / "fixtures/ocr/ppocrv6.json"
BUNDLED = {
    "det_small": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "rec_small": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def verify(path: Path, digest: str) -> None:
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != digest:
            raise ValueError(f"Incorrect model digest: {path}")


def prepare(root: Path, engines: list[str], download: bool = False) -> None:
    for name, digest in BUNDLED.items():
        verify(root / "libs/rapidocr/models" / f"PP-OCRv6_{name}.onnx", digest)
    for name, digest in json.loads(MANIFEST.read_text()).items():
        onnx = name.endswith(".onnx")
        if ("medium" if onnx else "paddle") not in engines:
            continue
        target = root / "models" / name
        if download and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            backend = "onnx" if onnx else "paddle"
            stage = "det" if "_det_" in name else "rec"
            url = f"{BASE}/{backend}/PP-OCRv6/{stage}/{name}"
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                candidate = Path(tmp) / "model"
                urllib.request.urlretrieve(url, candidate)
                verify(candidate, digest)
                candidate.replace(target)
        verify(target, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("assets", type=Path)
    prepare(parser.parse_args().assets, ["medium", "paddle"], download=True)
