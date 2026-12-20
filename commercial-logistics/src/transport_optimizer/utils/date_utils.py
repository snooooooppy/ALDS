"""日期处理工具"""

import datetime as dt
from typing import Optional

from ..config.settings import settings


def parse_date(value: str) -> Optional[dt.datetime]:
    """解析日期字符串，支持多种格式"""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    # 使用配置中的日期格式
    for f in settings.date_formats:
        try:
            return dt.datetime.strptime(s, f)
        except Exception:
            continue
    return None


def to_number(val: str) -> Optional[float]:
    """将字符串转换为数字"""
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return None
    s = s.replace(",", "")
    try:
        return float(s)
    except Exception:
        return None
