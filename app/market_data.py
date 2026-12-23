"""稳定的模拟行情适配器。

同一标的每次查询都走固定种子，报价从同一条日 K 序列的最后两根推导。
这里只产出领域数据，不负责 HTTP 字段包装。
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

TZ = timezone(timedelta(hours=8))
# 固定最后交易日，避免同一代码在不同日期打开时走势整体平移。
AS_OF = date(2026, 12, 1)
SESSION_CLOSE = (15, 0)
RANGES = {"1M": 22, "3M": 66, "6M": 132}
RANGE_BARS = {
    "1d": RANGES,
    "30m": {"1M": 176, "3M": 528, "6M": 1056},
}
PERIODS = ("1d", "30m")
FULL_RANGE = "6M"
HALF_HOUR_TIMES = ("10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00")


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    market: str
    kind: str
    base_price: float
    volatility: float
    base_volume: int


@dataclass(frozen=True)
class Listing:
    symbol: str
    name: str
    market: str
    kind: str


@dataclass(frozen=True)
class Candle:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class Quote:
    symbol: str
    name: str
    market: str
    kind: str
    currency: str
    price: float
    change: float
    change_percent: float
    open: float
    prev_close: float
    high: float
    low: float
    volume: int
    updated_at: str
    session_date: str


@dataclass(frozen=True)
class HistorySeries:
    symbol: str
    name: str
    market: str
    kind: str
    currency: str
    range_key: str
    points: tuple[Candle, ...]
    period: str = "1d"


class UnknownSymbolError(LookupError):
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(symbol)


class MarketDataAdapter(Protocol):
    def search(self, query: str) -> list[Listing]:
        """按代码或名称查找标的。"""

    def quote(self, symbol: str) -> Quote:
        """返回最新报价。未知代码抛出 UnknownSymbolError。"""

    def history(self, symbol: str, range_key: str, period: str = "1d") -> HistorySeries:
        """返回按时间升序的日 K 或 30m K 线。未知代码抛出 UnknownSymbolError。"""


INSTRUMENTS: tuple[Instrument, ...] = (
    Instrument("SH000001", "上证指数", "SH", "index", 3280.0, 0.011, 280_000_000_000),
    Instrument("SZ399001", "深证成指", "SZ", "index", 10450.0, 0.013, 360_000_000_000),
    Instrument("SZ399006", "创业板指", "SZ", "index", 2180.0, 0.018, 140_000_000_000),
    Instrument("SH000300", "沪深300", "SH", "index", 3920.0, 0.010, 220_000_000_000),
    Instrument("SH600519", "贵州茅台", "SH", "stock", 1486.0, 0.015, 32_000),
    Instrument("SZ000858", "五粮液", "SZ", "stock", 128.5, 0.017, 1_600_000),
    Instrument("SH601318", "中国平安", "SH", "stock", 52.4, 0.014, 48_000_000),
    Instrument("SZ000001", "平安银行", "SZ", "stock", 11.85, 0.013, 95_000_000),
    Instrument("SZ300260", "新莱应材", "SZ", "stock", 44.85, 0.020, 1_200_000),
)

_BY_SYMBOL = {item.symbol: item for item in INSTRUMENTS}


def _listing(item: Instrument) -> Listing:
    return Listing(item.symbol, item.name, item.market, item.kind)


def normalize_symbol(symbol: str) -> str:
    """把 SH600519 / 600519.SH / 600519 统一成 SH600519 口径。

    六位纯数字代码按 A 股常见前缀推断：6/9 开头为 SH，0/2/3 开头为 SZ。
    000001 这类同时存在 SH 指数和 SZ 股票的代码，建议使用带市场前缀的写法；
    纯数字时按 A 股股票推断为 SZ000001。
    """
    raw = (symbol or "").strip().upper()
    if not raw:
        raise UnknownSymbolError("")
    if "." in raw:
        code, _, market = raw.rpartition(".")
        if len(code) == 6 and code.isdigit() and market in {"SH", "SZ"}:
            return market + code
        raise UnknownSymbolError(raw)
    if len(raw) == 8 and raw[:2] in {"SH", "SZ"} and raw[2:].isdigit():
        return raw
    if len(raw) == 6 and raw.isdigit():
        if raw.startswith(("6", "9")):
            return "SH" + raw
        if raw.startswith(("0", "2", "3")):
            return "SZ" + raw
    raise UnknownSymbolError(raw)


def infer_kind(symbol: str) -> str:
    """按 A 股代码规则区分指数和股票，主要用于真实数据源。"""
    key = normalize_symbol(symbol)
    if key.startswith("SH000") or key.startswith("SZ399"):
        return "index"
    return "stock"


def _rng(symbol: str):
    """每个标的一条固定的随机序列，调用次数相同则结果相同。"""
    seed = int(hashlib.sha256(symbol.encode("utf-8")).hexdigest()[:8], 16) or 1
    state = seed & 0xFFFFFFFF

    def nxt() -> float:
        nonlocal state
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        return state / 4294967296

    return nxt


def _trading_days(count: int, end: date) -> list[date]:
    days: list[date] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    days.reverse()
    return days


def _money(value: float) -> float:
    number = round(float(value), 2)
    if not math.isfinite(number):
        return 0.0
    if number == 0:
        return 0.0
    return number


def _clamp_price(value: float, base: float) -> float:
    return min(max(value, base * 0.55), base * 1.7)


def _full_series(item: Instrument) -> tuple[Candle, ...]:
    rnd = _rng(item.symbol)
    price = item.base_price
    candles: list[Candle] = []
    for day in _trading_days(RANGES[FULL_RANGE], AS_OF):
        noise = rnd()
        gap = rnd()
        wick_up = rnd()
        wick_down = rnd()
        vol_noise = rnd()

        open_ = _clamp_price(price * (1 + (gap - 0.5) * item.volatility * 0.5), item.base_price)
        pull = (item.base_price - price) / item.base_price
        ret = (noise - 0.5) * item.volatility + pull * 0.05
        close = _clamp_price(open_ * (1 + ret), item.base_price)
        high = max(open_, close) * (1 + wick_up * item.volatility * 0.55)
        low = min(open_, close) * (1 - wick_down * item.volatility * 0.55)
        high = max(high, open_, close)
        low = min(max(low, 0.01), open_, close)
        volume = int(item.base_volume * (0.65 + vol_noise * 0.7) * (1 + min(abs(ret), 0.08) * 8))
        volume = max(volume, 1)
        open_r = _money(open_)
        close_r = _money(close)
        high_r = max(_money(high), open_r, close_r)
        low_r = min(_money(low), open_r, close_r)

        candles.append(
            Candle(
                time=day.isoformat(),
                open=open_r,
                high=high_r,
                low=low_r,
                close=close_r,
                volume=volume,
            )
        )
        price = close
    return tuple(candles)


def _half_hour_series(item: Instrument) -> tuple[Candle, ...]:
    """把模拟日 K 按固定规则拆成 8 根 30m K 线，供无网络或真实源失败时回退。"""
    rnd = _rng(item.symbol + "|30m")
    rows: list[Candle] = []
    for daily in _full_series(item):
        span = max(daily.high - daily.low, 0.01)
        weights = [0.75 + rnd() * 0.5 for _ in HALF_HOUR_TIMES]
        total_weight = sum(weights) or 1.0
        volumes: list[int] = []
        remaining = max(len(HALF_HOUR_TIMES), int(daily.volume))
        for index, weight in enumerate(weights):
            if index == len(weights) - 1:
                volume = max(1, remaining)
            else:
                volume = max(1, int(round(remaining * weight / total_weight)))
                guards = len(weights) - index - 1
                volume = min(volume, max(1, remaining - guards))
                remaining -= volume
            volumes.append(volume)
        previous = daily.open
        for index, label in enumerate(HALF_HOUR_TIMES):
            if index == len(HALF_HOUR_TIMES) - 1:
                close = daily.close
            else:
                fraction = (index + 1) / len(HALF_HOUR_TIMES)
                target = daily.open + (daily.close - daily.open) * fraction
                target += (rnd() - 0.5) * span * 0.35
                close = _money(min(max(target, daily.low), daily.high))
            open_ = _money(previous)
            high = max(open_, close) + rnd() * span * 0.1
            low = min(open_, close) - rnd() * span * 0.1
            high = min(daily.high, max(high, open_, close))
            low = max(daily.low, min(low, open_, close))
            if index == 1:
                high = daily.high
            if index == len(HALF_HOUR_TIMES) - 2:
                low = daily.low
            rows.append(
                Candle(
                    time=f"{daily.time} {label}",
                    open=open_,
                    high=_money(high),
                    low=_money(low),
                    close=close,
                    volume=max(1, volumes[index]),
                )
            )
            previous = close
    return tuple(rows)


class MockMarketAdapter:
    """内置演示标的。序列只依赖代码和固定截止日期。"""

    source = "mock"

    def supported(self) -> list[Listing]:
        return [_listing(item) for item in INSTRUMENTS]

    def search(self, query: str) -> list[Listing]:
        text = query.strip().lower()
        rows = self.supported()
        if not text:
            return rows
        return [row for row in rows if text in row.symbol.lower() or text in row.name.lower()]

    def quote(self, symbol: str) -> Quote:
        item = self._resolve(symbol)
        series = _full_series(item)
        last = series[-1]
        prev = series[-2]
        change = _money(last.close - prev.close)
        change_percent = _money(change / prev.close * 100) if prev.close else 0.0
        updated = datetime(
            AS_OF.year,
            AS_OF.month,
            AS_OF.day,
            SESSION_CLOSE[0],
            SESSION_CLOSE[1],
            tzinfo=TZ,
        )
        return Quote(
            symbol=item.symbol,
            name=item.name,
            market=item.market,
            kind=item.kind,
            currency="CNY",
            price=last.close,
            change=change,
            change_percent=change_percent,
            open=last.open,
            prev_close=prev.close,
            high=last.high,
            low=last.low,
            volume=last.volume,
            updated_at=updated.isoformat(),
            session_date=last.time,
        )

    def history(self, symbol: str, range_key: str, period: str = "1d") -> HistorySeries:
        if period not in RANGE_BARS or range_key not in RANGE_BARS[period]:
            raise ValueError(range_key)
        item = self._resolve(symbol)
        series = _full_series(item) if period == "1d" else _half_hour_series(item)
        points = series[-RANGE_BARS[period][range_key] :]
        return HistorySeries(
            symbol=item.symbol,
            name=item.name,
            market=item.market,
            kind=item.kind,
            currency="CNY",
            range_key=range_key,
            points=points,
            period=period,
        )

    def _resolve(self, symbol: str) -> Instrument:
        key = normalize_symbol(symbol)
        item = _BY_SYMBOL.get(key)
        if item is None:
            raise UnknownSymbolError(key)
        return item


if __name__ == "__main__":
    adapter = MockMarketAdapter()
    first = adapter.quote("SH000001")
    second = adapter.quote("SH000001")
    if first != second:
        raise SystemExit("quote is not stable")
    print(first.symbol, first.price, first.change, first.change_percent)
