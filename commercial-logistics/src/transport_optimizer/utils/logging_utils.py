"""日志处理工具"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..config.settings import settings


def setup_logging(
    log_file: str = None, 
    level: str = None, 
    console: bool = None
) -> logging.Logger:
    """初始化日志系统"""
    # 使用传入参数或默认配置
    log_file = log_file or settings.default_log_file
    level = level or settings.log_level
    console = console if console is not None else settings.log_console
    
    log_path = settings.get_log_path(log_file)
    
    root_logger = logging.getLogger()
    # 清理已存在的处理器，避免重复日志
    if root_logger.handlers:
        for h in list(root_logger.handlers):
            root_logger.removeHandler(h)

    level_upper = level.upper()
    try:
        numeric_level = getattr(logging, level_upper)
    except Exception:
        numeric_level = logging.INFO
    root_logger.setLevel(numeric_level)

    fmt = logging.Formatter(
        fmt=settings.log_format,
        datefmt=settings.log_date_format,
    )

    # 文件处理器
    file_handler = RotatingFileHandler(
        log_path, 
        maxBytes=settings.log_max_bytes, 
        backupCount=settings.log_backup_count, 
        encoding=settings.log_encoding
    )
    file_handler.setFormatter(fmt)
    file_handler.setLevel(numeric_level)
    root_logger.addHandler(file_handler)

    # 控制台处理器
    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(fmt)
        console_handler.setLevel(numeric_level)
        root_logger.addHandler(console_handler)

    logger = logging.getLogger("transport_optimizer")
    logger.debug("日志系统已初始化：file=%s level=%s console=%s", str(log_path), level_upper, console)
    return logger
