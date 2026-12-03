"""基于既有日 K 的规则预测。不访问网络，也不引入新的随机数。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import pstdev

from app.market_data import Candle

METHOD = "ma-drift"
HORIZON = "下一交易日"
NEUTRAL_GAP = 0.0015


@dataclass(frozen=True)
class Forecast:
    as_of: str
    horizon: str
    direction: str
    predicted_close: float
    low: float
    high: float
    last_close: float
    change: float
    change_percent: float
    confidence: str
    method: str
    reasons: tuple[str, ...]
    target_date: str
    summary: str


def _money(value: float) -> float:
    number = round(float(value), 2)
    if number == 0:
        return 0.0
    return number


def _signal(value: float) -> int:
    if value > NEUTRAL_GAP:
        return 1
    if value < -NEUTRAL_GAP:
        return -1
    return 0


def _signed_percent(value: float) -> str:
    return f"{value * 100:+.2f}%"


def _price(value: float) -> str:
    return f"{value:,.2f}"


def _next_session(session_date: str) -> str:
    day = date.fromisoformat(session_date) + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.isoformat()


def _named_signal(signal: int, bullish: str, bearish: str, neutral: str) -> str:
    if signal > 0:
        return bullish
    if signal < 0:
        return bearish
    return neutral


def forecast_from_candles(candles: tuple[Candle, ...] | list[Candle]) -> Forecast:
    closes = [candle.close for candle in candles]
    if len(closes) < 21:
        raise ValueError("预测至少需要 21 根日 K")

    last_close = closes[-1]
    ma5 = sum(closes[-5:]) / 5
    ma20 = sum(closes[-20:]) / 20
    ma_gap = (ma5 - ma20) / ma20 if ma20 else 0.0
    recent = closes[-11:]
    returns = [
        (recent[index] - recent[index - 1]) / recent[index - 1]
        for index in range(1, len(recent))
        if recent[index - 1]
    ]
    drift = sum(returns) / len(returns)
    vol = pstdev(returns) if len(returns) > 1 else 0.0
    raw_close = last_close * (1 + drift)
    predicted_close = _money(raw_close)
    low = min(_money(raw_close * (1 - vol)), predicted_close)
    high = max(_money(raw_close * (1 + vol)), predicted_close)
    if low <= 0:
        low = min(predicted_close, 0.01)
    change = _money(predicted_close - last_close)
    change_percent = _money(change / last_close * 100) if last_close else 0.0

    ma_signal = _signal(ma_gap)
    drift_signal = _signal(drift)
    if ma_signal == 0 and drift_signal == 0:
        direction = "flat"
        confidence = "low"
    elif ma_signal != 0 and ma_signal == drift_signal:
        direction = "up" if change > 0 else "down" if change < 0 else "flat"
        confidence = "high"
    elif ma_signal != 0 and drift_signal != 0:
        direction = "up" if change > 0 else "down" if change < 0 else "flat"
        confidence = "low"
    else:
        direction = "up" if change > 0 else "down" if change < 0 else "flat"
        confidence = "medium"

    if ma_signal > 0:
        ma_reason = "5 日均线高于 20 日均线"
    elif ma_signal < 0:
        ma_reason = "5 日均线低于 20 日均线"
    else:
        ma_reason = "5 日均线与 20 日均线接近"
    if drift_signal == 0:
        drift_reason = f"近 10 日平均变动 {_signed_percent(drift)}，小于 0.15%，视为中性"
    else:
        drift_reason = f"近 10 日平均每日变动为 {_signed_percent(drift)}"
    agreement = (
        f"{_named_signal(ma_signal, '均线偏多', '均线偏空', '均线视为中性')}，"
        f"{_named_signal(drift_signal, '近端涨跌偏多', '近端涨跌偏空', '近端涨跌视为中性')}"
    )
    band_reason = "区间按近 10 日波动包围预测收盘"
    direction_label = {"up": "看多", "down": "看空", "flat": "中性"}[direction]
    confidence_label = {"low": "低", "medium": "中", "high": "高"}[confidence]
    if change > 0:
        move = f"高 {abs(change_percent):.2f}%"
    elif change < 0:
        move = f"低 {abs(change_percent):.2f}%"
    else:
        move = "持平"
    if direction == "flat":
        closing = "变动小于 0.15% 的中性阈值，方向记为中性。"
    else:
        closing = f"方向按预测收盘计算，所以记为{direction_label}，置信度为{confidence_label}。"
    summary = (
        f"相对最新收盘 {_price(last_close)}，预测下一交易日收于 {_price(predicted_close)}，{move}。"
        f"{ma_reason}；{drift_reason}。{closing}"
    )

    return Forecast(
        as_of=candles[-1].time,
        horizon=HORIZON,
        direction=direction,
        predicted_close=predicted_close,
        low=low,
        high=high,
        last_close=last_close,
        change=change,
        change_percent=change_percent,
        confidence=confidence,
        method=METHOD,
        reasons=(ma_reason, drift_reason, agreement, band_reason),
        target_date=_next_session(candles[-1].time),
        summary=summary,
    )
