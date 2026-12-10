"""文本清洗、时间和股票代码规范化、去重哈希。"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

NOISE_PATTERNS = [
    r"[（(]\s*文章来源\s*[:：][^）)\n]+[）)]",
    r"(?m)^[ \t]*(?:文章来源\s*[:：]|免责声明\s*[:：]|点击查看原文)[^\n]*",
    r"本文仅供参考[，,]\s*不构成投资建议[。.]?",
    r"^\s*人民财讯\d{1,2}月\d{1,2}日电[，,]\s*",
    r"^\s*[（(]数据宝[）)]\s*",
]

_CODE_RE = re.compile(r"(?:SH|SZ|BJ)?([0-9]{6})(?:\.(?:SH|SZ|BJ))?", re.I)
CHINA_TZ = timezone(timedelta(hours=8))


def extract_stock_code(query: str) -> str | None:
    matched = _CODE_RE.fullmatch((query or "").strip())
    return matched[1] if matched else None


def normalize_query(query: str) -> str:
    text = (query or "").strip()
    return extract_stock_code(text) or text


def normalize_published_at(value: str | int | float | None) -> str:
    if value is None or value == "":
        return ""
    try:
        if isinstance(value, (int, float)) or str(value).strip().isdigit():
            timestamp = float(value)
            if abs(timestamp) > 10_000_000_000:
                timestamp /= 1000
            parsed = datetime.fromtimestamp(timestamp, CHINA_TZ)
        else:
            parsed = datetime.fromisoformat(str(value).strip().replace("/", "-"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(CHINA_TZ)
    except (ValueError, OSError, OverflowError):
        return ""
    return parsed.strftime("%Y-%m-%d %H:%M")


def clean_text(raw: str) -> str:
    soup = BeautifulSoup(raw or "", "html.parser")
    for tag in soup.find_all(["script", "style", "template"]):
        tag.decompose()
    for tag in soup.find_all(["br", "p", "div", "li", "section", "article", "blockquote", "tr"]):
        tag.insert_after("\n")
    text = soup.get_text().replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\u3000{2,}", "\n", text)
    for pattern in NOISE_PATTERNS:
        text = re.sub(pattern, "", text)
    lines = (re.sub(r"[ \t\u00a0\u3000]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def make_hash(stock_code: str, title: str, pub_date: str) -> str:
    day = (pub_date or "")[:10]
    key = f"{(stock_code or '').strip()}|{(title or '').strip()}|{day}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()
