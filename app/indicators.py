"""后端技术指标计算。

所有指标只使用当前 K 线及之前的数据；不足窗口的位置返回 None，
不填充 0，也不使用未来数据。前端的 MA/MACD/RSI/BOLL 都消费这里的结果。
"""

from __future__ import annotations

from statistics import pstdev
from typing import Iterable, Sequence

from app.market_data import Candle

MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
RSI_PERIOD = 14
BOLL_PERIOD = 20
BOLL_WIDTH = 2.0


def sma(values: Sequence[float | None], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if period <= 0:
        return result
    for index in range(period - 1, len(values)):
        window = values[index - period + 1 : index + 1]
        if any(value is None for value in window):
            continue
        result[index] = sum(window) / period
    return result


def ema(values: Sequence[float | None], period: int) -> list[float | None]:
    """以窗口内 SMA 为种子的 EMA；前导不足的位置为 None。"""
    result: list[float | None] = [None] * len(values)
    if period <= 0:
        return result
    start = next((index for index, value in enumerate(values) if value is not None), None)
    if start is None or start + period > len(values):
        return result
    seed_values = values[start : start + period]
    if any(value is None for value in seed_values):
        return result
    seed = sum(seed_values) / period
    result[start + period - 1] = seed
    alpha = 2 / (period + 1)
    for index in range(start + period, len(values)):
        value = values[index]
        previous = result[index - 1]
        if value is None or previous is None:
            continue
        result[index] = value * alpha + previous * (1 - alpha)
    return result


def macd(
    closes: Sequence[float], fast: int = MACD_FAST, slow: int = MACD_SLOW, signal: int = MACD_SIGNAL
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    fast_values = ema(closes, fast)
    slow_values = ema(closes, slow)
    dif = [
        fast_value - slow_value
        if fast_value is not None and slow_value is not None
        else None
        for fast_value, slow_value in zip(fast_values, slow_values)
    ]
    dea = ema(dif, signal)
    hist = [
        (dif_value - dea_value) * 2
        if dif_value is not None and dea_value is not None
        else None
        for dif_value, dea_value in zip(dif, dea)
    ]
    return dif, dea, hist


def _rsi_value(gain: float, loss: float) -> float:
    if loss == 0:
        return 100.0 if gain > 0 else 50.0
    if gain == 0:
        return 0.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def rsi(closes: Sequence[float], period: int = RSI_PERIOD) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if period <= 0 or len(closes) <= period:
        return result
    differences = [closes[index] - closes[index - 1] for index in range(1, len(closes))]
    gains = [max(diff, 0.0) for diff in differences]
    losses = [max(-diff, 0.0) for diff in differences]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period
    result[period] = _rsi_value(average_gain, average_loss)
    for index in range(period, len(differences)):
        average_gain = (average_gain * (period - 1) + gains[index]) / period
        average_loss = (average_loss * (period - 1) + losses[index]) / period
        result[index + 1] = _rsi_value(average_gain, average_loss)
    return result


def bollinger(
    closes: Sequence[float], period: int = BOLL_PERIOD, width: float = BOLL_WIDTH
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    middle = sma(closes, period)
    upper: list[float | None] = [None] * len(closes)
    lower: list[float | None] = [None] * len(closes)
    for index in range(period - 1, len(closes)):
        window = closes[index - period + 1 : index + 1]
        mean = middle[index]
        if mean is None:
            continue
        deviation = pstdev(window)
        upper[index] = mean + width * deviation
        lower[index] = mean - width * deviation
    return middle, upper, lower


def compute_indicators(points: Iterable[Candle]) -> list[dict[str, float | str | None]]:
    candles = list(points)
    closes = [float(point.close) for point in candles]
    volumes = [float(point.volume) for point in candles]

    ma5 = sma(closes, 5)
    ma10 = sma(closes, 10)
    ma20 = sma(closes, 20)
    ma60 = sma(closes, 60)
    volume_ma5 = sma(volumes, 5)
    volume_ma20 = sma(volumes, 20)
    macd_dif, macd_dea, macd_hist = macd(closes)
    rsi14 = rsi(closes)
    boll_mid, boll_upper, boll_lower = bollinger(closes)

    rows: list[dict[str, float | str | None]] = []
    for index, candle in enumerate(candles):
        rows.append(
            {
                "time": candle.time,
                "ma5": ma5[index],
                "ma10": ma10[index],
                "ma20": ma20[index],
                "ma60": ma60[index],
                "volume_ma5": volume_ma5[index],
                "volume_ma20": volume_ma20[index],
                "macd_dif": macd_dif[index],
                "macd_dea": macd_dea[index],
                "macd_hist": macd_hist[index],
                "rsi14": rsi14[index],
                "boll_mid": boll_mid[index],
                "boll_upper": boll_upper[index],
                "boll_lower": boll_lower[index],
            }
        )
    return rows
