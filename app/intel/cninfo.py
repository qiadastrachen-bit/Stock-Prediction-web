"""巨潮资讯网上市公司公告适配器。"""

from __future__ import annotations

from urllib.parse import urlencode, urljoin

import httpx

from app.intel.adapter import BaseStockAdapter, RawIntelItem, UpstreamError, article_url
from app.intel.cleaner import clean_text, extract_stock_code, normalize_published_at, normalize_query

CNINFO_QUERY = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
PDF_BASE = "https://static.cninfo.com.cn/"


class CninfoAnnAdapter(BaseStockAdapter):
    source = "cninfo_ann"
    headers = {
        **BaseStockAdapter.headers,
        "Referer": "https://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
        "Origin": "https://www.cninfo.com.cn",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
    }

    def fetch(self, query: str, limit: int = 15) -> list[RawIntelItem]:
        query = normalize_query(query)
        code = extract_stock_code(query)
        shanghai = code is not None and code.startswith(("6", "9"))
        org_prefix = "gssh" if shanghai else "gssz"
        form = {
            "stock": f"{code},{org_prefix}0{code}" if code else "",
            "searchkey": "" if code else query,
            "plate": "",
            "category": "",
            "trade": "",
            "column": "szse" if code and not shanghai else "sse",
            "columnTitle": "历史公告查询",
            "pageNum": "1",
            "pageSize": str(limit),
            "tabName": "fulltext",
            "sortName": "",
            "sortType": "",
            "limit": "",
            "showTitle": "",
            "seDate": "",
            "isHLtitle": "true",
        }
        with httpx.Client(headers=self.headers, timeout=10, follow_redirects=True) as client:
            response = client.post(CNINFO_QUERY, data=form)
            response.raise_for_status()
            data = response.json()
        return self.parse_response(data, query, limit)

    def parse_response(self, data: dict, query: str, limit: int) -> list[RawIntelItem]:
        if not isinstance(data, dict) or "announcements" not in data:
            raise UpstreamError("巨潮资讯网响应缺少公告列表。")
        rows = data.get("announcements")
        if rows is None and not data.get("totalAnnouncement"):
            return []
        if not isinstance(rows, list):
            raise UpstreamError("巨潮资讯网返回了异常的公告列表。")
        items = []
        for row in rows[:limit]:
            if not isinstance(row, dict):
                continue
            raw_title = row.get("announcementTitle") or ""
            title = clean_text(raw_title)
            raw = row.get("announcementContent") or raw_title
            published = normalize_published_at(row.get("announcementTime"))
            stock_code = normalize_query(row.get("secCode") or query)
            ann_id = row.get("announcementId")
            org_id = row.get("orgId")
            adjunct = row.get("adjunctUrl")
            url = article_url(urljoin(PDF_BASE, adjunct)) if adjunct else ""
            if not url and all((ann_id, org_id, published)):
                params = urlencode({
                    "stockCode": stock_code,
                    "announcementId": ann_id,
                    "orgId": org_id,
                    "announcementTime": published[:10],
                })
                url = f"https://www.cninfo.com.cn/new/disclosure/detail?{params}"
            if title and url and published:
                items.append(RawIntelItem(stock_code, self.source, title, raw, url, published))
        if rows and not items:
            raise UpstreamError("巨潮资讯网的公告缺少可用的标题、链接或日期。")
        return items
