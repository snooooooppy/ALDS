import os
import runpy
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "mode,flags,reason",
    [
        ("legacy", ["--direct"], "legacy mode"),
        ("rapid", ["--direct", "--queue"], "--direct cannot"),
        ("shadow", ["--direct", "--saturate"], "--direct cannot"),
        ("legacy", [], "synthetic PDF"),
    ],
)
def test_smoke_rejects_invalid_requests_before_contacting_service(monkeypatch, mode, flags, reason):
    script = Path(__file__).with_name("ocr_smoke.py")
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "1")
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", mode)
    monkeypatch.setattr(sys, "argv", [str(script), *flags])
    with open(os.devnull) as empty, pytest.raises(SystemExit, match=reason):
        monkeypatch.setattr(sys, "stdin", empty)
        runpy.run_path(str(script), run_name="__main__")
