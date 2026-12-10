"""东方财富个股新闻适配器。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.intel.cleaner import clean_text, normalize_published_at, normalize_query

SAMPLE_PATH = Path(__file__).resolve().parents[2] / "samples" / "sample_raw.json"
EASTMONEY_SEARCH = "https://search-api-web.eastmoney.com/search/jsonp"
SAMPLE_CODE = "600519"
SAMPLE_ALIASES = {SAMPLE_CODE, "贵州茅台", "茅台"}


class UpstreamError(RuntimeError):
    """数据源返回了无法使用的响应。"""


@dataclass
class RawIntelItem:
    stock_code: str
    source: str
    title: str
    raw_content: str
    url: str
    published_at: str


class BaseStockAdapter:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Referer": "https://so.eastmoney.com/",
        "Accept": "*/*",
    }
    source = "unknown"

    def fetch(self, query: str, limit: int = 15) -> list[RawIntelItem]:
        raise NotImplementedError


def _parse_jsonp(text: str) -> dict:
    text = text.strip().lstrip("\ufeff")
    if text.startswith("{"):
        return json.loads(text)
    wrapped = re.fullmatch(r"[\w$.]+\((.*)\)\s*;?", text, flags=re.S)
    if wrapped:
        return json.loads(wrapped[1])
    raise UpstreamError("东方财富返回了无法识别的 JSONP。")


def article_url(value: str) -> str:
    url = value.strip()
    if url.startswith("//"):
        url = "https:" + url
    try:
        parts = urlsplit(url)
        if parts.scheme in ("https", "http") and parts.hostname and parts.username is None:
            return url
    except ValueError:
        pass
    return ""


class EastMoneyNewsAdapter(BaseStockAdapter):
    source = "eastmoney_news"

    def fetch(self, query: str, limit: int = 15) -> list[RawIntelItem]:
        query = normalize_query(query)
        payload = {
            "uid": "",
            "keyword": query,
            "type": ["cmsArticleWebOld"],
            "client": "web",
            "clientType": "web",
            "clientVersion": "curr",
            "param": {
                "cmsArticleWebOld": {
                    "searchScope": "default",
                    "sort": "default",
                    "pageIndex": 1,
                    "pageSize": limit,
                    "preTag": "<em>",
                    "postTag": "</em>",
                }
            },
        }
        with httpx.Client(headers=self.headers, timeout=10, follow_redirects=True) as client:
            response = client.get(
                EASTMONEY_SEARCH,
                params={"cb": "jQuery351", "param": json.dumps(payload, ensure_ascii=False)},
            )
            response.raise_for_status()
            data = _parse_jsonp(response.text)
        return self.parse_response(data, query, limit)

    def parse_response(self, data: dict, query: str, limit: int) -> list[RawIntelItem]:
        if not isinstance(data, dict) or str(data.get("code")) != "0":
            raise UpstreamError("东方财富返回了异常的新闻列表。")
        result = data.get("result")
        rows = result.get("cmsArticleWebOld") if isinstance(result, dict) else None
        if not isinstance(rows, list):
            raise UpstreamError("东方财富响应缺少新闻列表。")
        items = []
        for row in rows[:limit]:
            if not isinstance(row, dict):
                continue
            title = clean_text(row.get("title") or "")
            url = article_url(row.get("url") or "")
            raw = row.get("content") or ""
            published = normalize_published_at(row.get("date"))
            if title and url and raw.strip() and published:
                items.append(RawIntelItem(query, self.source, title, raw, url, published))
        if rows and not items:
            raise UpstreamError("东方财富的新闻缺少可用的标题、摘要、链接或日期。")
        return items

    def fetch_from_sample(self, query: str, limit: int = 15) -> list[RawIntelItem]:
        if normalize_query(query) not in SAMPLE_ALIASES:
            raise ValueError("本地新闻快照仅支持 600519（贵州茅台）。")
        return self.parse_response(_parse_jsonp(SAMPLE_PATH.read_text(encoding="utf-8")), SAMPLE_CODE, limit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="获取东方财富个股新闻")
    parser.add_argument("query", nargs="?", default=SAMPLE_CODE, help="股票代码或关键词")
    parser.add_argument("--snapshot", action="store_true", help="读取 600519 的本地新闻快照")
    args = parser.parse_args(argv)
    adapter = EastMoneyNewsAdapter()
    fetch = adapter.fetch_from_sample if args.snapshot else adapter.fetch
    try:
        items = fetch(args.query)
    except (httpx.HTTPError, ValueError, UpstreamError, OSError) as exc:
        print(f"获取新闻失败：{exc}", file=sys.stderr)
        return 1
    print(f"query={args.query} source={adapter.source} mode={'snapshot' if args.snapshot else 'live'} count={len(items)}")
    for index, item in enumerate(items, start=1):
        print(f"\n[{index}] {item.title}")
        print(f"    time: {item.published_at}")
        print(f"    url:  {item.url}")
        print(f"    raw:  {item.raw_content.rstrip()}")
    if len(items) < 10:
        print(f"\n仅拿到 {len(items)} 条，CP1 需要至少 10 条。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
