"""真实行情服务：缓存、重试、失败回退和响应来源元数据。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Generic, TypeVar

from app.market.cache import MarketCache
from app.market.sina import MarketProviderError, SinaMarketAdapter
from app.market_data import (
    Candle,
    HistorySeries,
    Listing,
    MockMarketAdapter,
    Quote,
    TZ,
    UnknownSymbolError,
    normalize_symbol,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

QUOTE_TTL = 15.0
SEARCH_TTL = 3600.0
HISTORY_TTL = {"1d": 300.0, "30m": 120.0}


@dataclass(frozen=True)
class MarketMeta:
    source: str
    is_mock: bool
    cached: bool = False
    stale: bool = False
    fetched_at: str | None = None


@dataclass(frozen=True)
class MarketResult(Generic[T]):
    data: T
    meta: MarketMeta


class MarketUnavailableError(RuntimeError):
    """没有真实缓存且 Mock 也不支持该标的。"""


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, TZ).isoformat()


def _encode_listings(listings: list[Listing]) -> str:
    return json.dumps([asdict(item) for item in listings], ensure_ascii=False)


def _decode_listings(payload: str) -> list[Listing]:
    return [Listing(**item) for item in json.loads(payload)]


def _encode_history(series: HistorySeries) -> str:
    return json.dumps(asdict(series), ensure_ascii=False)


def _decode_history(payload: str) -> HistorySeries:
    raw = json.loads(payload)
    points = tuple(Candle(**item) for item in raw.pop("points"))
    return HistorySeries(**raw, points=points)


def _encode_quote(quote: Quote) -> str:
    return json.dumps(asdict(quote), ensure_ascii=False)


def _decode_quote(payload: str) -> Quote:
    return Quote(**json.loads(payload))


class MarketService:
    def __init__(
        self,
        primary: Any | None,
        mock: MockMarketAdapter | None = None,
        cache: MarketCache | None = None,
    ) -> None:
        self.primary = primary
        self.mock = mock or MockMarketAdapter()
        self.cache = cache or MarketCache()
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _lock_for(self, key: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(key, threading.Lock())

    @property
    def primary_source(self) -> str | None:
        return getattr(self.primary, "source", None) if self.primary is not None else None

    def featured(self) -> list[Listing]:
        if self.primary is not None and hasattr(self.primary, "featured"):
            return list(self.primary.featured())
        return self.mock.supported()

    def _mock_result(self, data: T) -> MarketResult[T]:
        return MarketResult(
            data=data,
            meta=MarketMeta(source="mock", is_mock=True, cached=False, stale=False),
        )

    def _primary_cached(
        self,
        key: str,
        ttl: float,
        fetcher: Callable[[], T],
        dumper: Callable[[T], str],
        loader: Callable[[str], T],
    ) -> MarketResult[T]:
        hit = self.cache.get(key)
        now = time.time()
        if hit is not None and now - hit.fetched_at <= ttl:
            try:
                return MarketResult(
                    data=loader(hit.payload),
                    meta=MarketMeta(
                        source=self.primary_source or "sina",
                        is_mock=False,
                        cached=True,
                        stale=False,
                        fetched_at=_iso(hit.fetched_at),
                    ),
                )
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                logger.warning("ignoring corrupt market cache entry %s", key)

        with self._lock_for(key):
            hit = self.cache.get(key)
            now = time.time()
            if hit is not None and now - hit.fetched_at <= ttl:
                try:
                    return MarketResult(
                        data=loader(hit.payload),
                        meta=MarketMeta(
                            source=self.primary_source or "sina",
                            is_mock=False,
                            cached=True,
                            stale=False,
                            fetched_at=_iso(hit.fetched_at),
                        ),
                    )
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    logger.warning("ignoring corrupt market cache entry %s", key)
            try:
                data = fetcher()
            except Exception as exc:
                logger.warning("market provider fetch failed for %s: %s", key, exc)
                if hit is not None:
                    try:
                        return MarketResult(
                            data=loader(hit.payload),
                            meta=MarketMeta(
                                source=self.primary_source or "sina",
                                is_mock=False,
                                cached=True,
                                stale=True,
                                fetched_at=_iso(hit.fetched_at),
                            ),
                        )
                    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                        logger.warning("stale market cache entry %s is corrupt", key)
                raise
            fetched_at = time.time()
            self.cache.put(key, dumper(data), fetched_at)
            return MarketResult(
                data=data,
                meta=MarketMeta(
                    source=self.primary_source or "sina",
                    is_mock=False,
                    cached=False,
                    stale=False,
                    fetched_at=_iso(fetched_at),
                ),
            )

    def _mock_quote(self, key: str) -> MarketResult[Quote]:
        return self._mock_result(self.mock.quote(key))

    def _mock_history(
        self, key: str, range_key: str, period: str
    ) -> MarketResult[HistorySeries]:
        return self._mock_result(self.mock.history(key, range_key, period))

    def search(self, query: str) -> MarketResult[list[Listing]]:
        text = (query or "").strip()
        if not text:
            if self.primary is not None:
                if hasattr(self.primary, "featured"):
                    listings = self.primary.featured()
                else:
                    listings = self.primary.search("")
                return MarketResult(
                    listings,
                    MarketMeta(source=self.primary_source or "sina", is_mock=False),
                )
            return self._mock_result(self.mock.search(""))
        if self.primary is not None:
            key = f"search:{self.primary_source}:{text.lower()}"
            try:
                return self._primary_cached(
                    key,
                    SEARCH_TTL,
                    lambda: self.primary.search(text),
                    _encode_listings,
                    _decode_listings,
                )
            except (MarketProviderError, UnknownSymbolError, OSError, ValueError):
                logger.warning("falling back to mock search for %r", text)
        return self._mock_result(self.mock.search(text))

    def quote(self, symbol: str) -> MarketResult[Quote]:
        key = normalize_symbol(symbol)
        if self.primary is not None:
            cache_key = f"quote:{self.primary_source}:{key}"
            try:
                return self._primary_cached(
                    cache_key,
                    QUOTE_TTL,
                    lambda: self.primary.quote(key),
                    _encode_quote,
                    _decode_quote,
                )
            except UnknownSymbolError as primary_error:
                try:
                    return self._mock_quote(key)
                except UnknownSymbolError:
                    raise primary_error
            except (MarketProviderError, OSError, ValueError) as primary_error:
                try:
                    return self._mock_quote(key)
                except UnknownSymbolError as exc:
                    raise MarketUnavailableError(
                        f"真实行情不可用，且 {key} 不在模拟标的范围内。"
                    ) from primary_error
        return self._mock_quote(key)

    def history(
        self, symbol: str, range_key: str, period: str = "1d"
    ) -> MarketResult[HistorySeries]:
        key = normalize_symbol(symbol)
        if self.primary is not None:
            cache_key = f"history:{self.primary_source}:{key}:{period}:{range_key}"
            try:
                return self._primary_cached(
                    cache_key,
                    HISTORY_TTL.get(period, 300.0),
                    lambda: self.primary.history(key, range_key, period),
                    _encode_history,
                    _decode_history,
                )
            except UnknownSymbolError as primary_error:
                try:
                    return self._mock_history(key, range_key, period)
                except UnknownSymbolError:
                    raise primary_error
            except (MarketProviderError, OSError, ValueError) as primary_error:
                try:
                    return self._mock_history(key, range_key, period)
                except UnknownSymbolError as exc:
                    raise MarketUnavailableError(
                        f"真实行情不可用，且 {key} 不在模拟标的范围内。"
                    ) from primary_error
        return self._mock_history(key, range_key, period)

    def health(self) -> MarketResult[Quote]:
        return self.quote("SH000001")


def build_market_service(provider: str | None = None) -> MarketService:
    name = (provider or os.getenv("MARKET_PROVIDER", "sina")).strip().lower()
    if name == "mock":
        primary = None
    else:
        primary = SinaMarketAdapter()
        if name != "sina":
            logger.warning("unknown MARKET_PROVIDER=%r; using sina", name)
    return MarketService(primary=primary, mock=MockMarketAdapter(), cache=MarketCache())


market_service = build_market_service()
