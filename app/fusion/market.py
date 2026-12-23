"""场内盘面特征。

只读取 decision_time 之前已经完成的日 K。技术指标由 app.indicators 计算，
这里把指标转换成统一方向的 [-1, 1] 信号，便于与文本侧量化值做同一量纲的融合。
"""

from __future__ import annotations

from statistics import pstdev
from typing import Sequence

from app.fusion.common import clamp, daily_return_map, pct_change
from app.indicators import compute_indicators
from app.market_data import Candle

MARKET_METHOD = "daily-technical-composite-v1"
MIN_BARS = 35

SIGNAL_WEIGHTS = {
    "trend_short": 0.25,
    "trend_long": 0.15,
    "momentum": 0.20,
    "macd": 0.15,
    "rsi": 0.10,
    "volume": 0.15,
}

FACTOR_LABELS = {
    "trend_short": "短期趋势（MA5/MA20）",
    "trend_long": "中期趋势（MA20/MA60）",
    "momentum": "20 日动量",
    "macd": "MACD 柱值",
    "rsi": "RSI14 动量位置",
    "volume": "量价配合",
}


def _tone(signal: float) -> str:
    if signal >= 0.05:
        return "positive"
    if signal <= -0.05:
        return "negative"
    return "neutral"


def _driver(factor: str, value: float, signal: float, description: str) -> dict:
    return {
        "factor": factor,
        "label": FACTOR_LABELS[factor],
        "value": round(value, 6),
        "signal": round(clamp(signal), 4),
        "tone": _tone(signal),
        "description": description,
    }


def _boll_position(close: float, lower, upper) -> float | None:
    if lower is None or upper is None or upper <= lower:
        return None
    return clamp((close - lower) / (upper - lower), 0.0, 1.0)


def compute_market_features(points: Sequence[Candle]) -> dict:
    """用最后一根已完成日 K 计算盘面特征与市场侧评分。"""
    points = list(points)
    if len(points) < MIN_BARS:
        raise ValueError(f"融合研判至少需要 {MIN_BARS} 根日 K（当前 {len(points)} 根）。")
    closes = [float(point.close) for point in points]
    indicators = compute_indicators(points)
    last = indicators[-1]
    close = closes[-1]
    volume = float(points[-1].volume)

    ret1 = pct_change(closes[-1], closes[-2])
    ret5 = pct_change(closes[-1], closes[-6])
    ret20 = pct_change(closes[-1], closes[-21])
    ma5, ma20, ma60 = last.get("ma5"), last.get("ma20"), last.get("ma60")
    macd_hist = last.get("macd_hist")
    rsi14 = last.get("rsi14")
    volume_ma20 = last.get("volume_ma20")
    volume_ratio = volume / volume_ma20 if volume_ma20 else None
    returns = daily_return_map(points)
    recent_returns = [value / 100 for value in list(returns.values())[-20:]]
    volatility_20 = pstdev(recent_returns) if len(recent_returns) > 1 else 0.0

    drivers: list[dict] = []
    if ma5 is not None and ma20 is not None:
        gap = ma5 / ma20 - 1
        drivers.append(
            _driver(
                "trend_short",
                gap,
                clamp(gap * 20),
                f"MA5 比 MA20 {'高' if gap >= 0 else '低'} {abs(gap) * 100:.2f}%",
            )
        )
    if ma20 is not None and ma60 is not None:
        gap = ma20 / ma60 - 1
        drivers.append(
            _driver(
                "trend_long",
                gap,
                clamp(gap * 15),
                f"MA20 比 MA60 {'高' if gap >= 0 else '低'} {abs(gap) * 100:.2f}%",
            )
        )
    drivers.append(
        _driver(
            "momentum",
            ret20,
            clamp(ret20 * 10),
            f"近 20 个交易日累计{'上涨' if ret20 >= 0 else '下跌'} {abs(ret20) * 100:.2f}%",
        )
    )
    if macd_hist is not None:
        macd_hist_pct = macd_hist / close * 100
        drivers.append(
            _driver(
                "macd",
                macd_hist_pct,
                clamp(macd_hist_pct * 4),
                f"MACD 柱值 {macd_hist:.4f}，占收盘价 {macd_hist_pct:+.2f}%",
            )
        )
    if rsi14 is not None:
        drivers.append(
            _driver(
                "rsi",
                rsi14,
                clamp((rsi14 - 50) / 25),
                f"RSI14={rsi14:.2f}（>50 偏强，<50 偏弱，≥70 超买，≤30 超卖）",
            )
        )
    if volume_ratio is not None:
        direction = 1 if ret5 >= 0 else -1
        drivers.append(
            _driver(
                "volume",
                volume_ratio,
                clamp((volume_ratio - 1) * 0.6) * direction,
                f"当日成交量是 20 日均量的 {volume_ratio:.2f} 倍；近 5 日{'上涨' if ret5 >= 0 else '下跌'} "
                f"{abs(ret5) * 100:.2f}%",
            )
        )

    total_weight = sum(SIGNAL_WEIGHTS[item["factor"]] for item in drivers)
    score = (
        sum(item["signal"] * SIGNAL_WEIGHTS[item["factor"]] for item in drivers) / total_weight
        if total_weight
        else 0.0
    )
    if score >= 0.2:
        bias = "偏强"
    elif score <= -0.2:
        bias = "偏弱"
    else:
        bias = "中性"

    risk_flags: list[str] = []
    if rsi14 is not None and rsi14 >= 70:
        risk_flags.append(f"RSI14={rsi14:.2f} 位于超买区")
    if rsi14 is not None and rsi14 <= 30:
        risk_flags.append(f"RSI14={rsi14:.2f} 位于超卖区")
    if volatility_20 >= 0.03:
        risk_flags.append(f"近 20 日波动率 {volatility_20 * 100:.2f}%，波动偏高")
    if volume_ratio is not None and volume_ratio >= 1.8:
        risk_flags.append(f"量比 {volume_ratio:.2f}，成交明显放大")
    if volume_ratio is not None and volume_ratio <= 0.6:
        risk_flags.append(f"量比 {volume_ratio:.2f}，成交明显缩量")

    returns_values = list(returns.values())
    base_rate_up = (
        sum(1 for value in returns_values if value > 0) / len(returns_values)
        if returns_values
        else 0.5
    )

    peak = closes[0]
    max_drawdown = 0.0
    for price in closes[-20:]:
        peak = max(peak, price)
        if peak:
            max_drawdown = min(max_drawdown, price / peak - 1)

    boll_lower, boll_upper = last.get("boll_lower"), last.get("boll_upper")
    return {
        "method": MARKET_METHOD,
        "as_of": points[-1].time[:10],
        "bars_used": len(points),
        "close": round(close, 4),
        "returns": {
            "1d": round(ret1, 6),
            "3d": round(pct_change(closes[-1], closes[-4]), 6),
            "5d": round(ret5, 6),
            "10d": round(pct_change(closes[-1], closes[-11]), 6),
            "20d": round(ret20, 6),
        },
        "ma5": ma5,
        "ma10": last.get("ma10"),
        "ma20": ma20,
        "ma60": ma60,
        "ma_gap_5_20": round(ma5 / ma20 - 1, 6) if ma5 is not None and ma20 else None,
        "ma_gap_20_60": round(ma20 / ma60 - 1, 6) if ma20 is not None and ma60 else None,
        "macd_dif": last.get("macd_dif"),
        "macd_dea": last.get("macd_dea"),
        "macd_hist": macd_hist,
        "macd_hist_pct": round(macd_hist / close * 100, 4) if macd_hist is not None else None,
        "rsi14": rsi14,
        "boll_mid": last.get("boll_mid"),
        "boll_upper": boll_upper,
        "boll_lower": boll_lower,
        "boll_position": _boll_position(close, boll_lower, boll_upper),
        "volume": volume,
        "volume_ma20": volume_ma20,
        "volume_ratio_20": round(volume_ratio, 4) if volume_ratio is not None else None,
        "volatility_20": round(volatility_20, 6),
        "max_drawdown_20": round(max_drawdown, 6),
        "base_rate_up": round(base_rate_up, 6),
        "return_days": len(returns_values),
        "drivers": drivers,
        "score": round(score, 4),
        "bias": bias,
        "risk_flags": risk_flags,
    }


def market_feature_rows(points: Sequence[Candle]) -> list[dict]:
    """逐交易日构造 ML 特征行；label 为下一交易日是否上涨，最后一行 label=None。

    行内只使用该日及之前的数据；label 使用下一日收盘，训练时最后一行不参与拟合。
    """
    points = list(points)
    if len(points) < MIN_BARS:
        return []
    closes = [float(point.close) for point in points]
    indicators = compute_indicators(points)
    rows: list[dict] = []
    for index in range(MIN_BARS - 1, len(points)):
        close = closes[index]
        previous = closes[index - 1]
        if not close or not previous:
            continue
        item = indicators[index]
        ma5, ma20 = item.get("ma5"), item.get("ma20")
        macd_hist = item.get("macd_hist")
        rsi14 = item.get("rsi14")
        volume_ma20 = item.get("volume_ma20")
        volume = float(points[index].volume)
        recent = [
            (closes[pos] - closes[pos - 1]) / closes[pos - 1] * 100
            for pos in range(index - 19, index + 1)
            if closes[pos - 1]
        ]
        next_close = closes[index + 1] if index + 1 < len(closes) else None
        rows.append(
            {
                "date": points[index].time[:10],
                "close": round(close, 4),
                "label": (next_close > close) if next_close is not None else None,
                "next_return": round(next_close / close - 1, 6) if next_close else None,
                "features": {
                    "ret1": close / previous - 1,
                    "ret5": close / closes[index - 5] - 1,
                    "ret20": close / closes[index - 20] - 1,
                    "ma_gap_5_20": (ma5 / ma20 - 1) if ma5 is not None and ma20 else 0.0,
                    "macd_hist_pct": (macd_hist / close * 100) if macd_hist is not None else 0.0,
                    "rsi_centered": ((rsi14 - 50) / 25) if rsi14 is not None else 0.0,
                    "volume_ratio_minus1": (volume / volume_ma20 - 1) if volume_ma20 else 0.0,
                    "volatility_20": pstdev(recent) if len(recent) > 1 else 0.0,
                },
            }
        )
    return rows
