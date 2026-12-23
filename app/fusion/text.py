"""场外文本特征量化。

在既有规则情绪/事件抽取之上做两件事：
1. 对回看窗口内的报道做“时间衰减 × 来源 × 直接相关性”加权，得到可比较的情绪指数；
2. 按交易日聚合文本特征，供 ML 对照模型使用，保证训练/预测的时间口径一致。
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, Sequence

from app.fusion.common import effective_trading_day, parse_time

TEXT_METHOD = "weighted-sentiment-event-v1"
HALF_LIFE_HOURS = 48.0
LABEL_THRESHOLD = 0.15
RECENCY_FLOOR = 0.15


def _events(item: dict) -> list[dict]:
    events = item.get("sentiment_events")
    if events is None:
        events = item.get("events")
    return list(events or [])


def _published(item: dict):
    return parse_time(item.get("published_at") or item.get("time"))


def _item_label(item: dict) -> str:
    label = item.get("sentiment_label")
    if label:
        return label
    score = float(item.get("sentiment_score") or 0.0)
    if score >= LABEL_THRESHOLD:
        return "bullish"
    if score <= -LABEL_THRESHOLD:
        return "bearish"
    return "neutral"


def _recency_weight(published: datetime, decision_at: datetime) -> float:
    age_hours = max(0.0, (decision_at - published).total_seconds() / 3600)
    return max(RECENCY_FLOOR, 0.5 ** (age_hours / HALF_LIFE_HOURS))


def _source_weight(item: dict) -> float:
    # 公司公告比聚合新闻更接近原始披露，权重略高；不做标的以外的来源加权。
    return 1.15 if item.get("source") == "cninfo_ann" else 1.0


def _relevance_weight(item: dict, symbol: str, name: str) -> float:
    title = str(item.get("title") or "")
    code = symbol[2:] if len(symbol) == 8 and symbol[:2] in {"SH", "SZ"} else symbol
    if (name and name in title) or (code and code in title):
        return 1.2
    return 1.0


def _label(score: float) -> str:
    if score >= LABEL_THRESHOLD:
        return "bullish"
    if score <= -LABEL_THRESHOLD:
        return "bearish"
    return "neutral"


def analyze_text_window(
    items: Iterable[dict],
    decision_at: datetime,
    symbol: str = "",
    name: str = "",
) -> dict:
    """回看窗口内的加权情绪指数、事件极性与证据。"""
    weighted: list[tuple[dict, datetime, float, float]] = []
    for item in items:
        published = _published(item)
        if published is None or published > decision_at:
            continue
        weight = (
            _recency_weight(published, decision_at)
            * _source_weight(item)
            * _relevance_weight(item, symbol, name)
        )
        weighted.append((item, published, weight, float(item.get("sentiment_score") or 0.0)))

    if not weighted:
        return {
            "method": TEXT_METHOD,
            "sample_count": 0,
            "score": 0.0,
            "raw_mean_score": 0.0,
            "label": "no_sample",
            "confidence": 0.0,
            "effective_score": 0.0,
            "event_balance": 0.0,
            "positive_events": 0,
            "negative_events": 0,
            "positive_news": 0,
            "negative_news": 0,
            "neutral_news": 0,
            "event_types": [],
            "evidence": [],
            "top_items": [],
            "news_days": [],
            "half_life_hours": HALF_LIFE_HOURS,
            "as_of": decision_at.strftime("%Y-%m-%d %H:%M"),
            "note": "回看窗口内没有已入库新闻/公告，文本侧不参与加权，文本权重自动置零。",
        }

    total_weight = sum(weight for _, _, weight, _ in weighted)
    score = sum(weight * value for _, _, weight, value in weighted) / total_weight
    score = max(-1.0, min(1.0, score))
    raw_mean = sum(value for _, _, _, value in weighted) / len(weighted)

    positive_events = negative_events = 0
    positive_confidence = negative_confidence = 0.0
    event_types: dict[tuple[str, str], dict] = {}
    evidence: list[dict] = []
    seen_evidence: set[tuple[str, str]] = set()
    news_days: set[str] = set()
    for item, published, _weight, _score in weighted:
        news_days.add(published.strftime("%Y-%m-%d"))
        for event in _events(item):
            polarity = event.get("polarity") or "neutral"
            event_type = event.get("type") or "未分类"
            confidence = float(event.get("confidence") or 0.0)
            if polarity == "positive":
                positive_events += 1
                positive_confidence += confidence
            elif polarity == "negative":
                negative_events += 1
                negative_confidence += confidence
            key = (event_type, polarity)
            aggregate = event_types.setdefault(
                key, {"type": event_type, "polarity": polarity, "count": 0, "confidence_sum": 0.0}
            )
            aggregate["count"] += 1
            aggregate["confidence_sum"] += confidence
            evidence_key = (event_type, str(event.get("evidence") or ""))
            if evidence_key not in seen_evidence and len(evidence) < 6:
                seen_evidence.add(evidence_key)
                evidence.append(
                    {
                        "type": event_type,
                        "polarity": polarity,
                        "confidence": confidence,
                        "evidence": event.get("evidence"),
                        "evidence_source": event.get("evidence_source"),
                        "title": item.get("title"),
                        "url": item.get("url"),
                        "published_at": item.get("published_at") or item.get("time"),
                    }
                )

    labels = [_item_label(item) for item, _, _, _ in weighted]
    event_type_list = []
    for aggregate in event_types.values():
        count = aggregate["count"]
        event_type_list.append(
            {
                "type": aggregate["type"],
                "polarity": aggregate["polarity"],
                "count": count,
                "avg_confidence": round(aggregate["confidence_sum"] / count, 4) if count else 0.0,
            }
        )
    event_type_list.sort(key=lambda item: (-item["count"], item["type"]))

    total_event_confidence = positive_confidence + negative_confidence
    event_balance = (
        (positive_confidence - negative_confidence) / total_event_confidence
        if total_event_confidence
        else 0.0
    )
    confidence = min(1.0, (len(weighted) / 5.0) ** 0.5)
    top_items = sorted(weighted, key=lambda entry: (entry[2] * abs(entry[3]), entry[2]), reverse=True)
    top_payload = [
        {
            "title": item.get("title"),
            "published_at": item.get("published_at") or item.get("time"),
            "source": item.get("source_label") or item.get("source"),
            "url": item.get("url"),
            "sentiment_score": round(value, 4),
            "sentiment_label": _item_label(item),
            "weight": round(weight, 4),
            "events": [event.get("type") for event in _events(item)],
        }
        for item, _published_at, weight, value in top_items[:8]
    ]

    return {
        "method": TEXT_METHOD,
        "sample_count": len(weighted),
        "score": round(score, 4),
        "raw_mean_score": round(raw_mean, 4),
        "label": _label(score),
        "confidence": round(confidence, 4),
        "effective_score": round(score * confidence, 4),
        "event_balance": round(event_balance, 4),
        "positive_events": positive_events,
        "negative_events": negative_events,
        "positive_news": labels.count("bullish"),
        "negative_news": labels.count("bearish"),
        "neutral_news": labels.count("neutral"),
        "event_types": event_type_list,
        "evidence": evidence,
        "top_items": top_payload,
        "news_days": sorted(news_days),
        "half_life_hours": HALF_LIFE_HOURS,
        "as_of": decision_at.strftime("%Y-%m-%d %H:%M"),
        "note": (
            "情绪分来自既有规则词典/事件模板；本条只做时间衰减、来源与相关性加权，"
            "不改变每条新闻的原始极性。"
        ),
    }


def daily_text_series(
    items: Iterable[dict],
    trading_dates: Sequence[str],
    decision_at: datetime,
) -> dict[str, dict]:
    """把新闻按“盘面可观察到的交易日”聚合，供 ML 特征和训练使用。"""
    groups: dict[str, list[tuple[dict, float]]] = {}
    for item in items:
        published = _published(item)
        if published is None or published > decision_at:
            continue
        day = effective_trading_day(published, trading_dates)
        if day is None:
            continue
        groups.setdefault(day, []).append((item, float(item.get("sentiment_score") or 0.0)))

    series: dict[str, dict] = {}
    for day, group in groups.items():
        scores = [score for _, score in group]
        positive = negative = 0
        positive_confidence = negative_confidence = 0.0
        for item, _score in group:
            for event in _events(item):
                polarity = event.get("polarity") or "neutral"
                confidence = float(event.get("confidence") or 0.0)
                if polarity == "positive":
                    positive += 1
                    positive_confidence += confidence
                elif polarity == "negative":
                    negative += 1
                    negative_confidence += confidence
        series[day] = {
            "date": day,
            "score": round(sum(scores) / len(scores), 4) if scores else 0.0,
            "count": len(group),
            "positive_events": positive,
            "negative_events": negative,
            "positive_confidence": round(positive_confidence, 4),
            "negative_confidence": round(negative_confidence, 4),
        }
    return series


def text_feature_rows(
    series: dict[str, dict],
    trading_dates: Sequence[str],
    lookback: int = 5,
) -> dict[str, dict]:
    """每个交易日回看最近 lookback 个交易日的文本特征。

    没有新闻的交易日不进入情绪平均的分母，避免“没有消息”把已有情绪稀释成 0；
    同时保留 news_count 让模型自己学习样本密度。
    """
    result: dict[str, dict] = {}
    for index, day in enumerate(trading_dates):
        window = trading_dates[max(0, index - lookback + 1) : index + 1]
        weighted_score = 0.0
        weight_sum = 0.0
        news_count = 0
        positive_confidence = 0.0
        negative_confidence = 0.0
        for age, date_key in enumerate(reversed(window)):
            entry = series.get(date_key)
            if not entry or not entry.get("count"):
                continue
            weight = 0.7 ** age
            weighted_score += weight * float(entry.get("score") or 0.0)
            weight_sum += weight
            news_count += int(entry.get("count") or 0)
            positive_confidence += float(entry.get("positive_confidence") or 0.0)
            negative_confidence += float(entry.get("negative_confidence") or 0.0)
        density = positive_confidence + negative_confidence
        result[day] = {
            "text_score_5d": round(weighted_score / weight_sum, 4) if weight_sum else 0.0,
            "text_news_5d": news_count,
            "text_event_balance_5d": (
                round((positive_confidence - negative_confidence) / density, 4) if density else 0.0
            ),
        }
    return result
