"""34 列旧订单的 Backup 合并列拆分（R1–R5）。"""

from __future__ import annotations

import re
from dataclasses import dataclass

_LABEL_WORDS = [
    "收货人及电话",
    "及电话",
    "第二联系人",
    "备用联系电话",
    "备用电话",
    "联系电话",
    "联系方式",
    "联系人",
    "Secondary contact",
    "Contact number",
    "Contact",
    "Phone",
    "Tel",
    "电话",
    "手机",
]
_LABELS_DESC = sorted(_LABEL_WORDS, key=len, reverse=True)
_PHONE_RE = re.compile(r"(?<!\d)(?:\d{3,4}-\d{6,8}|1\d{10}|\d{7,12})(?!\d)")
_BRACKET_RE = re.compile(r"[【】\[\]（）()]")
_SEP_CHARS_RE = re.compile(r"[【】\[\]（）()/\\,，;；:：\-]+")


@dataclass(frozen=True)
class BackupSplit:
    name: str
    contact: str
    need_review: bool


def _join_sep(sep: str) -> str:
    if ("，" in sep or "," in sep) and re.search(r"[,，]\s", sep):
        return "， "
    return "，"


def split_backup(raw: object) -> BackupSplit:
    text = "" if raw is None else str(raw).strip()
    if not text or not re.search(r"[\w一-鿿]", text):
        return BackupSplit("", "", False)

    clean = text
    for word in _LABELS_DESC:
        clean = re.sub(re.escape(word) + r"\s*[：:]?\s*", " ", clean, flags=re.IGNORECASE)
    clean = _BRACKET_RE.sub(" ", clean)

    matches = list(_PHONE_RE.finditer(clean))
    if not matches:
        remainder = re.sub(r"\s+", "", _SEP_CHARS_RE.sub(" ", clean))
        if re.search(r"\d", text) and remainder:
            return BackupSplit(text, "", True)
        return BackupSplit(remainder, "", False)

    contacts = [match.group() for match in matches]
    contact = contacts[0]
    for index in range(len(matches) - 1):
        sep = clean[matches[index].end() : matches[index + 1].start()]
        contact += _join_sep(sep) + contacts[index + 1]

    remainder = re.sub(r"\s+", "", _SEP_CHARS_RE.sub(" ", _PHONE_RE.sub(" ", clean)))
    return BackupSplit(remainder, contact, False)


__all__ = ["BackupSplit", "split_backup"]
