"""P10.1 scoring and asset checks run without Docker, downloads or model dependencies."""

import hashlib
import io
import json

import ocr_assets
import ocr_compare
import pytest


def test_model_digest_mismatch_is_blocking(tmp_path):
    model = tmp_path / "test.onnx"
    model.write_bytes(b"synthetic")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    ocr_assets.verify(model, digest)
    model.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Incorrect model digest"):
        ocr_assets.verify(model, digest)


def test_benchmark_keeps_dev_pages_separate_and_counts_misses(monkeypatch, capsys):
    monkeypatch.setattr(ocr_compare.sys, "stdin", io.StringIO('{"scan":"YQ==","mixed":"Yg=="}'))
    monkeypatch.setattr(ocr_compare.subprocess, "check_output", lambda *args, **kw: kw["input"])
    calls = []

    def fake_ocr(image):
        calls.append(image)
        if image == b"a":
            return "物料编码：DEMO-01 批号：L201 数量：164 单位：B"
        return "TEST-021 / COPY"

    monkeypatch.setattr(ocr_compare, "configure", lambda _: fake_ocr)
    ocr_compare.worker("legacy", 2)
    report = json.loads(capsys.readouterr().out)
    assert calls == [b"a", b"b"] * 3
    assert report["pages"] == 4
    assert report["rows"]["scan"][0]["单位"] == "B"
    assert report["rows"]["scan"][0]["cartons"] == ""
    assert not report["rows"]["mixed"][0]["物料编码"]
