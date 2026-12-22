"""Offline, single-flight PNG recognition. No order or database access."""

import hashlib
import io
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import rapidocr
from PIL import Image
from rapidocr import RapidOCR

DIGESTS = {
    "det_small": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "rec_small": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}
MODEL = "PP-OCRv6-small"
LIMIT = 18 * 1024**2
busy = threading.Lock()


def load():
    cv2.setNumThreads(1)
    params = {
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 1280,
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": 1,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }
    for name, digest in DIGESTS.items():
        path = Path(rapidocr.__file__).parent / "models" / f"PP-OCRv6_{name}.onnx"
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise RuntimeError("Invalid model checksum")
        params[name[:3].title() + ".model_path"] = str(path)
    model = RapidOCR(params=params)
    image = np.full((160, 560, 3), 255, np.uint8)
    cv2.putText(image, "OCR 123", (30, 110), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 4)
    if not model(image).txts:
        raise RuntimeError("Recognition warmup failed")
    return model


def recognize(model, data, task, page):
    start = monotonic()
    with Image.open(io.BytesIO(data), formats=["PNG"]) as img:
        width, height = img.size
        if max(img.size) > 2400 or min(img.size) < 32 or img.is_animated:
            raise ValueError
        image = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2BGR)
    result = model(image)
    blocks = []
    if result.txts:
        for text, box, score in zip(result.txts, result.boxes, result.scores, strict=True):
            blocks.append(dict(text=text, box=box.tolist(), confidence=float(score)))
    return dict(
        task=task,
        page=page,
        width=width,
        height=height,
        blocks=blocks,
        engine="rapidocr-3.10.1",
        model=MODEL,
        detector_max_side=1280,
        elapsed_ms=round((monotonic() - start) * 1000),
    )


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def reply(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/ready":
            self.reply(200, {"model": MODEL})
        else:
            self.reply(404, {})

    def do_POST(self):
        if self.path != "/v1/recognize":
            return self.reply(404, {})
        if self.headers.get("Content-Type") != "image/png":
            return self.reply(415, {})
        task = self.headers.get("X-Task", "")
        if not re.fullmatch("[a-f0-9]{32}", task):
            return self.reply(400, {})
        try:
            page = int(self.headers["X-Page"])
            size = int(self.headers["Content-Length"])
        except (ValueError, TypeError):
            return self.reply(400, {})
        if not 1 <= page <= 20 or not 0 < size <= LIMIT:
            return self.reply(413, {})
        if not busy.acquire(False):
            return self.reply(429, {})
        try:
            data = self.rfile.read(size)
            if len(data) != size:
                return self.reply(400, {})
            result = recognize(model, data, task, page)
        except (OSError, ValueError, Image.DecompressionBombError):
            return self.reply(422, {})
        except Exception:
            return self.reply(503, {})
        finally:
            busy.release()
        self.reply(200, result)


if __name__ == "__main__":
    model = load()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
