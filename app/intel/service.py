"""抓取、清洗和入库。"""

from __future__ import annotations

import logging

import httpx

from app.intel.adapter import EastMoneyNewsAdapter, UpstreamError
from app.intel.cleaner import clean_text, make_hash, normalize_query
from app.intel.db import insert_many, list_items
from app.intel.events import SCOPE_LABELS, group_articles, stock_code_for_query
from app.intel.registry import resolve

LOGGER = logging.getLogger(__name__)
SOURCE_LABEL = {"eastmoney_news": "新闻", "cninfo_ann": "公告"}


def _require_query(query: str) -> str:
    normalized = normalize_query(query)
    if not normalized:
        raise ValueError("请输入股票代码或关键词。")
    return normalized


def fetch_and_store(query: str, source: str = "all", limit: int = 15, snapshot: bool = False) -> dict:
    query = _require_query(query)
    adapters = resolve(source)
    failures = []
    if snapshot:
        if source not in ("all", "eastmoney_news"):
            raise ValueError("本地快照仅包含东方财富新闻。")
        raw_items = EastMoneyNewsAdapter().fetch_from_sample(query, limit=limit)
    else:
        raw_items = []
        for adapter in adapters:
            try:
                raw_items.extend(adapter.fetch(query, limit=limit))
            except (httpx.HTTPError, UpstreamError, ValueError) as exc:
                LOGGER.warning("Fetching %s failed: %s", adapter.source, exc)
                failures.append(f"{SOURCE_LABEL[adapter.source]}来源暂时无法读取。")
        if len(failures) == len(adapters):
            raise UpstreamError("场外数据源暂时不可用，请稍后重试。")

    rows = []
    for item in raw_items:
        subject = normalize_query(item.stock_code or query)
        code = stock_code_for_query(subject) or subject
        rows.append(
            {
                "stock_code": code,
                "source": item.source,
                "title": item.title,
                "raw_content": item.raw_content,
                "clean_content": clean_text(item.raw_content),
                "url": item.url,
                "content_hash": make_hash(code, item.title, item.published_at),
                "published_at": item.published_at,
            }
        )
    inserted, skipped, references_added = insert_many(rows, query=query) if rows else (0, 0, 0)
    result = {
        "query": query,
        "fetched": len(raw_items),
        "inserted": inserted,
        "skipped": skipped,
        "mode": "snapshot" if snapshot else "live",
    }
    if references_added:
        result["references_added"] = references_added
    if failures:
        result["warnings"] = failures
    return result


def read_intel(query: str, source: str = "all", sort: str = "time", scope: str = "all") -> dict:
    query = _require_query(query)
    resolve(source)
    if scope != "all" and scope not in SCOPE_LABELS:
        raise ValueError("范围仅支持 all、stock、industry、market 或 unknown。")
    items, events = group_articles(list_items(query, stock_code_for_query(query)), query, sort, scope, source)
    for item in items:
        item["source_label"] = SOURCE_LABEL.get(item["source"], item["source"])
    return {
        "total": len(items), "items": items, "events": events, "event_total": len(events),
        "query": query, "sort": sort, "source": source, "scope": scope,
    }
