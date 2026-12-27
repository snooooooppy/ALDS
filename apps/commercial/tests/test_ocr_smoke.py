import io
import runpy
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "mode,flags",
    [
        ("legacy", ["--direct"]),
        ("rapid", ["--direct", "--queue"]),
        ("rapid", ["--direct", "--saturate"]),
        ("shadow", ["--direct"]),
        ("shadow", ["--queue", "--saturate"]),
        ("shadow", ["--queue", "--failure"]),
        ("shadow", ["--queue", "--text"]),
        ("rapid", ["--failure", "--text"]),
        ("rapid", []),
        ("rapid", ["--queue"]),
        ("rapid", ["--saturate"]),
        ("legacy", []),
    ],
)
def test_smoke_rejects_invalid_requests_before_contacting_service(monkeypatch, mode, flags):
    script = Path(__file__).with_name("ocr_smoke.py")
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "1")
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", mode)
    monkeypatch.setattr(sys, "argv", [str(script), *flags])
    with io.TextIOWrapper(io.BytesIO()) as empty, pytest.raises(SystemExit) as error:
        monkeypatch.setattr(sys, "stdin", empty)
        runpy.run_path(str(script), run_name="__main__")
    if mode == "legacy" and not flags:
        assert error.value.code == "Supply a synthetic PDF on stdin"
    else:
        assert error.value.code == 2
