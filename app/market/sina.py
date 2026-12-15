"""新浪公开 A 股行情适配器。

V1 的真实数据主源：实时报价、日线/30m K 线、代码/名称搜索。
只使用 httpx 和 Python 标准库，不引入 AkShare/Tushare 依赖。
"""

from __future__ import annotations

from datetime import datetime
import json
import re
import time
from urllib.parse import quote
from typing import Iterable

import httpx

from app.market_data import (
    Candle,
    HistorySeries,
    INSTRUMENTS,
    Listing,
    Quote,
    RANGE_BARS,
    TZ,
    UnknownSymbolError,
    infer_kind,
    normalize_symbol,
)

SOURCE = "sina"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131 Safari/537.36"
    ),
    "Referer": "https://finance.sina.com.cn/",
    "Accept": "application/json,text/plain,*/*",
}
TIMEOUT = 10.0


class MarketProviderError(RuntimeError):
    """上游不可达、超时或响应格式异常。"""


class SinaMarketAdapter:
    source = SOURCE

    def __init__(self) -> None:
        self._names: dict[str, Listing] = {
            item.symbol: Listing(item.symbol, item.name, item.market, item.kind)
            for item in INSTRUMENTS
        }

    def featured(self) -> list[Listing]:
        return [self._names[item.symbol] for item in INSTRUMENTS]

    def _remember(self, listing: Listing) -> None:
        self._names[listing.symbol] = listing

    def _get_text(self, url: str, *, encoding: str = "utf-8") -> str:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = httpx.get(
                    url,
                    headers=HEADERS,
                    timeout=TIMEOUT,
                    follow_redirects=True,
                )
                response.raise_for_status()
                return response.content.decode(encoding, errors="replace")
            except (httpx.HTTPError, OSError) as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(0.35)
        raise MarketProviderError(f"新浪行情请求失败：{last_error}") from last_error

    @staticmethod
    def _query_code(query: str) -> str:
        text = query.strip()
        matched = re.match(
            r"^(?:(?:SH|SZ)\.?)?([0-9]{6})(?:\.(?:SH|SZ))?$", text, re.IGNORECASE
        )
        source = matched.group(1) if matched else text
        return quote(source, safe="")

    def search(self, query: str) -> list[Listing]:
        text = (query or "").strip()
        if not text:
            return self.featured()
        url = "https://suggest3.sinajs.cn/suggest/type=11&key=" + self._query_code(text)
        raw = self._get_text(url, encoding="gb18030")
        return self.parse_search(raw)

    def parse_search(self, raw: str) -> list[Listing]:
        try:
            body = raw.split('suggestvalue="', 1)[1].rsplit('"', 1)[0]
        except IndexError:
            return []
        results: list[Listing] = []
        seen: set[str] = set()
        for entry in body.split(";"):
            fields = entry.split(",")
            if len(fields) < 6 or fields[1] != "11":
                continue
            code = fields[2].strip()
            full = fields[3].strip().lower()
            name = fields[0].strip()
            if not name or len(code) != 6 or not code.isdigit():
                continue
            if not full.startswith(("sh", "sz")):
                continue
            symbol = full[:2].upper() + code
            if symbol in seen:
                continue
            seen.add(symbol)
            listing = Listing(symbol, name, symbol[:2], infer_kind(symbol))
            self._remember(listing)
            results.append(listing)
            if len(results) >= 12:
                break
        return results

    def quote(self, symbol: str) -> Quote:
        key = normalize_symbol(symbol)
        raw = self._get_text(
            "https://hq.sinajs.cn/list=" + key.lower(), encoding="gb18030"
        )
        return self.parse_quote(key, raw)

    def parse_quote(self, symbol: str, raw: str) -> Quote:
        key = normalize_symbol(symbol)
        matched = re.search(r'hq_str_[a-z]{2}[0-9]{6}="([^"]*)"', raw)
        if not matched or not matched.group(1):
            raise UnknownSymbolError(key)
        fields = matched.group(1).split(",")
        if len(fields) < 32 or not fields[0].strip():
            raise MarketProviderError(f"新浪报价格式异常：{key}")
        name = fields[0].strip()
        try:
            price = float(fields[3])
            prev_close = float(fields[2])
            open_price = float(fields[1])
            high = float(fields[4])
            low = float(fields[5])
            volume = int(float(fields[8] or 0))
            date_text = fields[30].strip()
            time_text = fields[31].strip()
            updated = (
                datetime.strptime(f"{date_text} {time_text}", "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=TZ)
            )
        except ValueError as exc:
            raise MarketProviderError(f"新浪报价字段无法解析：{key}") from exc
        except IndexError as exc:
            raise MarketProviderError(f"新浪报价字段不足：{key}") from exc
        change = round(price - prev_close, 2)
        change_percent = round(change / prev_close * 100, 2) if prev_close else 0.0
        listing = Listing(key, name, key[:2], infer_kind(key))
        self._remember(listing)
        return Quote(
            symbol=key,
            name=name,
            market=key[:2],
            kind=listing.kind,
            currency="CNY",
            price=price,
            change=change,
            change_percent=change_percent,
            open=open_price,
            prev_close=prev_close,
            high=high,
            low=low,
            volume=volume,
            updated_at=updated.isoformat(),
            session_date=date_text,
        )

    def history(self, symbol: str, range_key: str, period: str = "1d") -> HistorySeries:
        if period not in RANGE_BARS or range_key not in RANGE_BARS[period]:
            raise ValueError(range_key)
        key = normalize_symbol(symbol)
        count = RANGE_BARS[period][range_key]
        scale = 240 if period == "1d" else 30
        url = (
            "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
            f"?symbol={key.lower()}&scale={scale}&ma=no&datalen={count}"
        )
        raw = self._get_text(url, encoding="utf-8")
        return self.parse_history(key, period, range_key, raw)

    def parse_history(
        self, symbol: str, period: str, range_key: str, raw: str
    ) -> HistorySeries:
        key = normalize_symbol(symbol)
        try:
            rows = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MarketProviderError(f"新浪 K 线响应不是 JSON：{key}") from exc
        if not isinstance(rows, list) or not rows:
            raise UnknownSymbolError(key)
        points: list[Candle] = []
        for row in rows:
            try:
                raw_time = str(row["day"])
                time_text = raw_time[:16] if period == "30m" else raw_time[:10]
                points.append(
                    Candle(
                        time=time_text,
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=int(float(row.get("volume") or 0)),
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise MarketProviderError(f"新浪 K 线字段无法解析：{key}") from exc
        points.sort(key=lambda item: item.time)
        listing = self._names.get(key) or Listing(key, key, key[:2], infer_kind(key))
        self._remember(listing)
        return HistorySeries(
            symbol=key,
            name=listing.name,
            market=listing.market,
            kind=listing.kind,
            currency="CNY",
            range_key=range_key,
            points=tuple(points),
            period=period,
        )

    def iter_featured(self) -> Iterable[Listing]:
        return iter(self.featured())
