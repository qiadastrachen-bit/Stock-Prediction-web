"""事件研究：把新闻事件映射到可观察的交易日，再计算异常收益。

这里度量的是“同期关联”（个股日收益 − 基准日收益），不是因果证明。
规则文档和页面都会明确写出这一点，避免把相关性包装成因果。
"""

from __future__ import annotations

from datetime import datetime

from app.fusion.common import (
    daily_return_map,
    effective_trading_day,
    parse_time,
    volume_ma20_map,
)

CAUSAL_METHOD = "event-study-abnormal-return-v1"
ABNORMAL_THRESHOLD_PERCENT = 1.0
MAX_GRAPH_EVENTS = 10


def _short(text: str, limit: int = 30) -> str:
    value = str(text or "")
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _association(polarity: str, abnormal: float) -> str:
    if abs(abnormal) < ABNORMAL_THRESHOLD_PERCENT:
        return "无显著异动"
    if polarity == "bullish" and abnormal > 0:
        return "同向异动"
    if polarity == "bearish" and abnormal < 0:
        return "同向异动"
    if polarity == "neutral":
        return "中性伴随"
    return "反向异动"


def build_causal_graph(
    rows: list[dict],
    daily_points,
    benchmark_points,
    decision_at: datetime,
    benchmark_symbol: str = "SH000300",
    benchmark_name: str = "沪深300",
) -> dict:
    points = list(daily_points)
    trading_dates = [point.time[:10] for point in points]
    stock_returns = daily_return_map(points)
    benchmark_returns = daily_return_map(list(benchmark_points or []))
    volume_ma = volume_ma20_map(points)
    volume_by_date = {point.time[:10]: float(point.volume) for point in points}
    benchmark_available = bool(benchmark_points)
    next_date = {
        trading_dates[index]: trading_dates[index + 1]
        for index in range(len(trading_dates) - 1)
    }

    events: list[dict] = []
    row_index = 0
    for row in rows:
        if not row.get("included"):
            continue
        published = parse_time(row.get("time"))
        if published is None or published > decision_at:
            continue
        day = effective_trading_day(published, trading_dates)
        if day is None or day not in stock_returns:
            continue
        stock_return = stock_returns[day]
        benchmark_return = benchmark_returns.get(day, 0.0) if benchmark_available else 0.0
        abnormal = stock_return - benchmark_return
        following = next_date.get(day)
        car1 = abnormal
        if following is not None and following in stock_returns and following <= trading_dates[-1]:
            next_abnormal = stock_returns[following] - (
                benchmark_returns.get(following, 0.0) if benchmark_available else 0.0
            )
            car1 = abnormal + next_abnormal
        volume = volume_by_date.get(day)
        ma20 = volume_ma.get(day)
        volume_ratio = volume / ma20 if (volume and ma20) else None
        polarity = row.get("sentiment_label") or "neutral"
        event_names = [event.get("type") for event in (row.get("events") or []) if event.get("type")]
        association = _association(polarity, abnormal)
        events.append(
            {
                "id": f"event-{row_index}",
                "title": row.get("title"),
                "url": row.get("url"),
                "published_at": row.get("time"),
                "effective_date": day,
                "sentiment_label": polarity,
                "sentiment_score": row.get("sentiment_score"),
                "event_types": event_names or ["未分类"],
                "stock_return_percent": round(stock_return, 4),
                "benchmark_return_percent": round(benchmark_return, 4),
                "abnormal_return_percent": round(abnormal, 4),
                "car01_percent": round(car1, 4),
                "volume_ratio_20": round(volume_ratio, 4) if volume_ratio is not None else None,
                "association": association,
                "significant": abs(abnormal) >= ABNORMAL_THRESHOLD_PERCENT,
            }
        )
        row_index += 1

    events.sort(key=lambda item: (item["effective_date"], str(item["published_at"])))
    graph_events = events[-MAX_GRAPH_EVENTS:]

    market_nodes: dict[str, dict] = {}
    edges: list[dict] = []
    for event in graph_events:
        date_key = event["effective_date"]
        market_id = f"market-{date_key}"
        market_nodes.setdefault(
            market_id,
            {
                "id": market_id,
                "type": "market",
                "date": date_key,
                "abnormal_return_percent": event["abnormal_return_percent"],
                "stock_return_percent": event["stock_return_percent"],
                "volume_ratio_20": event["volume_ratio_20"],
            },
        )
        edges.append(
            {
                "source": event["id"],
                "target": market_id,
                "association": event["association"],
                "same_direction": event["association"] == "同向异动",
                "weight": round(abs(event["abnormal_return_percent"]), 4),
            }
        )

    nodes = [
        {
            "id": event["id"],
            "type": "event",
            "label": _short(event["title"]),
            "time": event["published_at"],
            "effective_date": event["effective_date"],
            "sentiment_label": event["sentiment_label"],
            "sentiment_score": event["sentiment_score"],
            "event_types": event["event_types"],
            "abnormal_return_percent": event["abnormal_return_percent"],
            "association": event["association"],
        }
        for event in graph_events
    ]
    nodes.extend(market_nodes.values())

    aggregate: dict[str, dict] = {}
    for event in events:
        for event_type in event["event_types"]:
            item = aggregate.setdefault(
                event_type,
                {
                    "type": event_type,
                    "count": 0,
                    "abnormal_sum": 0.0,
                    "car_sum": 0.0,
                    "same_direction": 0,
                    "significant": 0,
                },
            )
            item["count"] += 1
            item["abnormal_sum"] += event["abnormal_return_percent"]
            item["car_sum"] += event["car01_percent"]
            item["same_direction"] += 1 if event["association"] == "同向异动" else 0
            item["significant"] += 1 if event["significant"] else 0
    event_impact = [
        {
            "type": item["type"],
            "count": item["count"],
            "mean_abnormal_return_percent": round(item["abnormal_sum"] / item["count"], 4),
            "mean_car01_percent": round(item["car_sum"] / item["count"], 4),
            "same_direction_ratio": round(item["same_direction"] / item["count"], 4),
            "significant_count": item["significant"],
        }
        for item in aggregate.values()
    ]
    event_impact.sort(key=lambda item: (-item["count"], item["type"]))

    significant = [event for event in events if event["significant"]]
    same_direction = [event for event in events if event["association"] == "同向异动"]
    opposite = [event for event in events if event["association"] == "反向异动"]
    return {
        "method": CAUSAL_METHOD,
        "benchmark": {
            "symbol": benchmark_symbol,
            "name": benchmark_name,
            "available": benchmark_available,
        },
        "note": (
            "异常收益 = 个股当日涨跌幅 − 基准当日涨跌幅；15:00 后或非交易日发布的消息映射到下一个交易日。"
            "该结果只表示事件与盘面异动的同期关联，不能证明因果；窗口内可能有其他未观测因素。"
        ),
        "threshold_percent": ABNORMAL_THRESHOLD_PERCENT,
        "events": events,
        "graph": {
            "nodes": nodes,
            "edges": edges,
            "event_count": len(graph_events),
            "market_node_count": len(market_nodes),
            "max_events": MAX_GRAPH_EVENTS,
        },
        "event_impact": event_impact,
        "summary": {
            "event_count": len(events),
            "significant_count": len(significant),
            "same_direction_count": len(same_direction),
            "opposite_direction_count": len(opposite),
            "mean_abs_abnormal_return_percent": (
                round(sum(abs(event["abnormal_return_percent"]) for event in events) / len(events), 4)
                if events
                else 0.0
            ),
        },
    }
