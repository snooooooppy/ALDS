"""结构化日志：轮转文件 + 控制台，隐藏订单内容与个人信息由调用方负责。"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from pathlib import Path

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s"
_MAX_BYTES = 5 * 1024 * 1024
_BACKUP_COUNT = 5


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = "-"
        return True


def configure_logging(log_dir: Path, level: str = "INFO") -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if getattr(root, "_alds_configured", False):
        return

    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    formatter = logging.Formatter(_LOG_FORMAT)
    request_filter = _RequestIdFilter()

    if os.getenv("ALDS_REQUIRE_LOGIN") in ("1", "http-test"):
        # The maintenance worker prunes dated files only after a verified backup.
        file_handler: logging.FileHandler = TimedRotatingFileHandler(
            log_dir / "alds.log", when="midnight", utc=True, encoding="utf-8"
        )
    else:
        file_handler = RotatingFileHandler(
            log_dir / "alds.log",
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(request_filter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(request_filter)

    root.addHandler(file_handler)
    root.addHandler(console_handler)
    root._alds_configured = True  # type: ignore[attr-defined]
