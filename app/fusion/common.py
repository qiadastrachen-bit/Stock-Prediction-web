"""时间与数值的公共工具。

所有时间都按中国交易时段（Asia/Shanghai）理解；新闻与行情的对齐规则集中在这里，
避免各个模块各自实现一套导致未来数据泄漏。
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Iterable, Sequence

from app.intel.cleaner import CHINA_TZ

SESSION_CLOSE_HOUR = 15


def parse_time(value) -> datetime | None:
    """把字符串/时间统一成带时区的中国时间。无法解析返回 None。"""
    if isinstance(value, datetime):
        parsed = value
    else:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CHINA_TZ)
    return parsed.astimezone(CHINA_TZ)


def local_naive(value: datetime) -> datetime:
    return value.astimezone(CHINA_TZ).replace(tzinfo=None)


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-min(value, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -60.0))
    return z / (1.0 + z)


def mean(values: Iterable[float]) -> float:
    numbers = list(values)
    return sum(numbers) / len(numbers) if numbers else 0.0


def visible_daily_points(points, decision_at: datetime):
    """严格按 decision_time 截断日 K。

    日 K 的时间只有日期；只有决策时刻不早于 15:00，才把决策日当天的收盘视为已知。
    这样在 10:00 做历史回看时，不会误用当天 15:00 的收盘价。
    """
    last_date = decision_at.date().isoformat()
    include_same_day = decision_at.hour >= SESSION_CLOSE_HOUR
    visible = []
    for point in points:
        date_key = point.time[:10]
        if date_key < last_date or (include_same_day and date_key == last_date):
            visible.append(point)
    return visible


def effective_trading_day(published: datetime, trading_dates: Sequence[str]) -> str | None:
    """把一条新闻映射到“盘面可观察到它的交易日”。

    规则：
    - 交易日 15:00 前（含 15:00）发布 -> 当日收盘可见；
    - 15:00 后发布、周末/节假日发布 -> 下一个交易日；
    - 早于行情起点或晚于行情终点 -> None（无法在可见盘面中观察）。
    """
    if not trading_dates:
        return None
    local = published.astimezone(CHINA_TZ)
    day = local.date().isoformat()
    if day > trading_dates[-1]:
        return None
    if day < trading_dates[0]:
        # 仅把紧邻行情起点的周末/节假日补到首个交易日；太久远的历史消息不硬塞进样本。
        first_date = datetime.fromisoformat(trading_dates[0]).date()
        return trading_dates[0] if (first_date - local.date()).days <= 4 else None
    if day in trading_dates:
        if local.hour < SESSION_CLOSE_HOUR or (
            local.hour == SESSION_CLOSE_HOUR and local.minute == 0 and local.second == 0
        ):
            return day
        later = [item for item in trading_dates if item > day]
        return later[0] if later else None
    befor = [item for item in trading_dates if item >= day]
    return befor[0] if befor else None


def daily_return_map(points) -> dict[str, float]:
    """日收益（百分比），以收盘价相对上一交易日计算。"""
    result: dict[str, float] = {}
    previous = None
    for point in points:
        if previous:
            result[point.time[:10]] = (point.close - previous.close) / previous.close * 100
        previous = point
    return result


def volume_ma20_map(points) -> dict[str, float | None]:
    """每个交易日的 20 日均量；不足 20 根时为 None。"""
    result: dict[str, float | None] = {}
    volumes: list[float] = []
    for point in points:
        volumes.append(float(point.volume))
        if len(volumes) >= 20:
            result[point.time[:10]] = sum(volumes[-20:]) / 20
        else:
            result[point.time[:10]] = None
    return result


def pct_change(current: float, previous: float) -> float:
    return (current - previous) / previous if previous else 0.0


def finite(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default
