"""阶段四：把场外文本与场内盘面在 decision_time 下对齐并生成综合研判。

主线：
1. 复用阶段三的 report/alignment（统一 decision_time，新闻防未来）；
2. 文本侧：加权情绪 + 事件极性/证据；
3. 盘面侧：日线收益、均线、MACD、RSI、量比、波动率；
4. 融合：预先设定权重的可解释融合分 -> 上涨概率；KiT 仅在对齐时参与；
5. 对照：纯 Python 逻辑回归（盘面-only vs 盘面+文本）做滚动评估；
6. 解释：多空辩论、事件—异动关联图谱；
7. 输出：JSON + 完整 Markdown 报告。
"""

from __future__ import annotations

import math
from datetime import datetime
from urllib.parse import quote as url_quote

from app.fusion import METHOD_VERSION
from app.fusion import llm as llm_client
from app.fusion.causal import build_causal_graph
from app.fusion.common import (
    clamp,
    effective_trading_day,
    parse_time,
    sigmoid,
    visible_daily_points,
)
from app.fusion.debate import rule_debate
from app.fusion.market import MIN_BARS, compute_market_features, market_feature_rows
from app.fusion.model import run_ml_fusion
from app.fusion.text import (
    analyze_text_window,
    daily_text_series,
    text_feature_rows,
)
from app.intel.cleaner import CHINA_TZ
from app.intel.service import read_intel
from app.market.service import MarketUnavailableError, market_service
from app.market_data import RANGE_BARS, UnknownSymbolError
from app.report import _fusion, build_alignment, build_report

DISCLAIMER = (
    "本报告为课程项目自动生成，不构成投资建议；行情来自公开网页接口，文本情绪为规则基线，"
    "ML 对照模型样本有限，事件研究只反映同期关联而非因果。"
)
SENTIMENT_LABELS = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性", "no_sample": "无样本"}
DIRECTION_THRESHOLD = 0.55
MAX_TABLE_EVENTS = 15


def _fmt(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:.{digits}f}"


def _pct(value, digits: int = 2, signed: bool = True) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number * 100:+.{digits}f}%" if signed else f"{number * 100:.{digits}f}%"


def _escape(text) -> str:
    return " ".join(str(text or "").split()).replace("|", "/")


def _display_name(symbol: str, name: str) -> str:
    """缓存里可能只存了代码；用内置清单补一个更可读的名称。"""
    if name and name != symbol:
        return name
    try:
        for listing in market_service.featured():
            if listing.symbol == symbol:
                return listing.name
    except Exception:  # noqa: BLE001 - 名称只是展示，失败就沿用原值
        pass
    return name


def _kit_score(kit: dict) -> float:
    metrics = ((kit.get("case") or {}).get("metrics")) or {}
    median = float(metrics.get("median_return") or 0.0)
    up_share = float(metrics.get("up_path_share") or 0.0)
    return clamp(0.5 * math.tanh(median * 20.0) + 0.5 * clamp((up_share - 0.5) * 4.0))


def _compose_fusion(report: dict, market: dict, text: dict, kit: dict) -> dict:
    kit_used = bool(kit.get("used_in_conclusion"))
    kit_score = _kit_score(kit) if kit_used else None
    text_effective = float(text["score"]) * float(text["confidence"])
    if text["sample_count"] == 0:
        weights = {"text": 0.0, "market": 0.8 if kit_used else 1.0, "kit": 0.2 if kit_used else 0.0}
    elif kit_used:
        weights = {"text": 0.30, "market": 0.45, "kit": 0.25}
    else:
        weights = {"text": 0.35, "market": 0.65, "kit": 0.0}

    scores = {
        "text": text_effective,
        "market": float(market["score"]),
        "kit": float(kit_score) if kit_score is not None else 0.0,
    }
    labels = {
        "text": "场外文本（加权情绪 × 置信度）",
        "market": "场内盘面（技术综合）",
        "kit": "KiT 多路径（仅对齐时）",
    }
    total_weight = sum(weights.values()) or 1.0
    contributions = []
    for factor in ("text", "market", "kit"):
        weight = weights[factor] / total_weight
        contribution = weight * scores[factor]
        contributions.append(
            {
                "factor": factor,
                "label": labels[factor],
                "weight": round(weight, 4),
                "value": round(scores[factor], 4),
                "contribution": round(contribution, 4),
                "available": factor != "kit" or kit_used,
            }
        )
    fusion_score = round(sum(item["contribution"] for item in contributions), 4)

    base_rate = float(market["base_rate_up"])
    base_rate = min(max(base_rate, 0.05), 0.95)
    probability_up = sigmoid(math.log(base_rate / (1 - base_rate)) + 1.8 * fusion_score)
    agreement = (
        1.0
        if text["sample_count"] == 0
        else 1.0 - abs(text_effective - float(market["score"])) / 2.0
    )
    confidence_base = 0.4 * agreement + 0.4 * float(text["confidence"]) + 0.2 * (
        1.0 if kit_used else 0.5
    )
    # 融合分越接近 0，方向信息越弱；置信度必须同时反映“样本置信”与“信号强度”。
    signal_strength = min(1.0, abs(fusion_score) / 0.35)
    confidence_value = confidence_base * (0.35 + 0.65 * signal_strength)
    if float(market["volatility_20"]) >= 0.03:
        confidence_value -= 0.1
    if text["sample_count"] == 0:
        confidence_value = min(confidence_value, 0.45)
    confidence_value = round(clamp(confidence_value, 0.0, 1.0), 4)
    confidence_label = "高" if confidence_value >= 0.7 else ("中" if confidence_value >= 0.45 else "低")

    scenario = _fusion(
        market["bias"],
        market["score"],
        {
            "sample_count": text["sample_count"],
            "label": text["label"],
            "score": text["score"],
        },
        kit,
    )
    if scenario.get("label") == "信号不足":
        direction = "中性"
    elif probability_up >= DIRECTION_THRESHOLD:
        direction = "偏多"
    elif probability_up <= 1 - DIRECTION_THRESHOLD:
        direction = "偏空"
    else:
        direction = "中性"
    if confidence_value < 0.45:
        if probability_up >= 0.6:
            direction = "偏多"
        elif probability_up <= 0.4:
            direction = "偏空"
        else:
            direction = "中性"

    return {
        "method": "transparent-logistic-fusion-v1",
        "horizon": "下一交易日",
        "score": fusion_score,
        "probability_up": round(probability_up, 4),
        "probability_down": round(1 - probability_up, 4),
        "base_rate_up": round(base_rate, 4),
        "direction": direction,
        "confidence_value": confidence_value,
        "confidence_label": confidence_label,
        "label": scenario.get("label") or "信号不足",
        "scenario": scenario.get("scenario") or "",
        "news_label": scenario.get("news_label") or text["label"],
        "market_bias": market["bias"],
        "kit_bias": scenario.get("kit_bias"),
        "kit_used": kit_used,
        "weights": {key: round(value / total_weight, 4) for key, value in weights.items()},
        "contributions": contributions,
        "text_effective_score": round(text_effective, 4),
        "market_score": market["score"],
        "kit_score": round(kit_score, 4) if kit_score is not None else None,
        "agreement": round(agreement, 4),
        "formula": (
            "text_effective = text_score × text_confidence；"
            "fusion_score = Σ(weight_i × score_i)；"
            "probability_up = sigmoid(logit(base_rate) + 1.8 × fusion_score)"
        ),
        "note": (
            "权重为先验设定：文本噪声大、样本稀疏且日期粒度较粗，权重低于连续可得的盘面数据；"
            "KiT 只在 symbol/period/decision_time 同时对及时才加入。概率是模型输出，不是收益保证。"
        ),
    }


def _llm_context(data: dict) -> dict:
    causal = data["causal_graph"]
    return {
        "symbol": data["symbol"],
        "name": data["name"],
        "decision_time": data["decision_time"],
        "text": {
            "sample_count": data["text_features"]["sample_count"],
            "score": data["text_features"]["score"],
            "confidence": data["text_features"]["confidence"],
            "label": data["text_features"]["label"],
            "event_types": data["text_features"]["event_types"],
            "evidence": data["text_features"]["evidence"][:4],
        },
        "market": {
            "close": data["market_features"]["close"],
            "returns": data["market_features"]["returns"],
            "score": data["market_features"]["score"],
            "bias": data["market_features"]["bias"],
            "drivers": data["market_features"]["drivers"],
            "risk_flags": data["market_features"]["risk_flags"],
        },
        "fusion": {
            "label": data["fusion"]["label"],
            "scenario": data["fusion"]["scenario"],
            "score": data["fusion"]["score"],
            "probability_up": data["fusion"]["probability_up"],
            "base_rate_up": data["fusion"]["base_rate_up"],
            "confidence_label": data["fusion"]["confidence_label"],
            "weights": data["fusion"]["weights"],
        },
        "causal": {
            "summary": causal["summary"],
            "events": [
                {
                    "title": event["title"],
                    "effective_date": event["effective_date"],
                    "sentiment_label": event["sentiment_label"],
                    "abnormal_return_percent": event["abnormal_return_percent"],
                    "association": event["association"],
                }
                for event in causal["events"][-6:]
            ],
        },
        "ml": data["ml"],
    }


def build_fusion_report(
    symbol: str,
    period: str = "1d",
    range_key: str = "3M",
    window_hours: int = 72,
    decision_time: str | None = None,
    use_llm: bool = True,
) -> dict:
    if period not in RANGE_BARS:
        raise ValueError("period 仅支持 1d 或 30m")
    if range_key not in RANGE_BARS[period]:
        raise ValueError("range 仅支持 1M、3M 或 6M")
    if not 1 <= window_hours <= 720:
        raise ValueError("window_hours 仅支持 1 到 720")

    report = build_report(
        symbol,
        period=period,
        range_key=range_key,
        window_hours=window_hours,
        decision_time=decision_time,
    )
    report["name"] = _display_name(report["symbol"], report["name"])
    alignment = build_alignment(
        symbol,
        period=period,
        range_key=range_key,
        window_hours=window_hours,
        decision_time=decision_time,
    )
    decision_at = parse_time(report["decision_time"])
    if decision_at is None:
        raise ValueError("decision_time 无法解析。")

    try:
        daily_result = market_service.history(report["symbol"], "6M", "1d")
    except (UnknownSymbolError, MarketUnavailableError):
        raise
    daily_points = visible_daily_points(list(daily_result.data.points), decision_at)
    if len(daily_points) < MIN_BARS:
        raise ValueError(f"融合研判至少需要 {MIN_BARS} 根日 K（当前 {len(daily_points)} 根）。")
    market_features = compute_market_features(daily_points)
    training_dates = [point.time[:10] for point in daily_points]

    included_rows = [row for row in alignment["rows"] if row.get("included")]
    text_features = analyze_text_window(
        included_rows,
        decision_at,
        symbol=report["symbol"],
        name=report["name"],
    )
    included_news = []
    for row in included_rows:
        published = parse_time(row.get("time"))
        included_news.append(
            {
                "time": row.get("time"),
                "effective_date": effective_trading_day(published, training_dates)
                if published
                else None,
                "source": row.get("source_label"),
                "title": row.get("title"),
                "url": row.get("url"),
                "sentiment_label": row.get("sentiment_label"),
                "sentiment_score": row.get("sentiment_score"),
                "events": [event.get("type") for event in (row.get("events") or [])],
            }
        )
    excluded_news = [
        {"time": row.get("time"), "title": row.get("title"), "reason": row.get("reason")}
        for row in alignment["rows"]
        if not row.get("included")
    ]

    # 训练/ML 使用 decision_time 之前全部已入库文本；报告结论使用回看窗口。
    try:
        all_news = read_intel(
            report["symbol"],
            source="all",
            sort="time",
            scope="all",
            before=report["decision_time"],
        )
        all_items = all_news["items"]
    except ValueError:
        all_items = []
    daily_series = daily_text_series(all_items, training_dates, decision_at)
    daily_text_rows = text_feature_rows(daily_series, training_dates)
    market_rows = market_feature_rows(daily_points)
    samples = []
    for row in market_rows:
        features = dict(row["features"])
        features.update(
            daily_text_rows.get(
                row["date"],
                {"text_score_5d": 0.0, "text_news_5d": 0, "text_event_balance_5d": 0.0},
            )
        )
        samples.append({"date": row["date"], "features": features, "label": row["label"]})
    ml = run_ml_fusion(samples)

    kit = report["kit"]
    fusion = _compose_fusion(report, market_features, text_features, kit)

    benchmark_points = None
    benchmark_source = None
    benchmark_available = False
    try:
        benchmark_result = market_service.history("SH000300", "6M", "1d")
        benchmark_points = visible_daily_points(list(benchmark_result.data.points), decision_at)
        benchmark_source = benchmark_result.meta.source
        benchmark_available = bool(benchmark_points)
    except (UnknownSymbolError, MarketUnavailableError, ValueError):
        benchmark_points = None
    causal = build_causal_graph(
        alignment["rows"],
        daily_points,
        benchmark_points,
        decision_at,
    )
    causal["benchmark"]["available"] = benchmark_available
    if benchmark_source:
        causal["benchmark"]["source"] = benchmark_source
    else:
        causal["benchmark"]["source"] = "unavailable"
        causal["note"] = (
            causal["note"]
            + " 当前无法取得沪深300基准，异常收益退化为个股绝对涨跌，关联判断需更谨慎。"
        )

    data = {
        "generated_at": report["generated_at"],
        "method_version": METHOD_VERSION,
        "symbol": report["symbol"],
        "name": report["name"],
        "decision_time": report["decision_time"],
        "mode": report["mode"],
        "period": period,
        "range": range_key,
        "window_hours": window_hours,
        "sources": {
            **report["sources"],
            "daily": daily_result.meta.source,
            "daily_is_mock": daily_result.meta.is_mock,
            "benchmark": benchmark_source or "unavailable",
        },
        "alignment": {
            "decision_time": report["decision_time"],
            "news_since": report["alignment"]["news_since"],
            "news_before": report["alignment"]["news_before"],
            "all_count": alignment["counts"]["all"],
            "included_count": alignment["counts"]["included"],
            "excluded_count": alignment["counts"]["excluded"],
            "included_news": included_news,
            "excluded_news": excluded_news,
            "as_of": alignment["as_of"],
            "rules": [
                "新闻只使用 published_at ≤ decision_time 的记录；更早的只作背景，更晚的剔除。",
                "交易日 15:00 前（含 15:00）发布的消息对应当日盘面；15:00 后或非交易日发布的消息对应下一个交易日。",
                "日 K 在决策时刻 15:00 前视为未完成，不进入当日特征。",
                "ML 标签只使用 decision_time 之前已知的下一交易日收益，决策日样本不参与拟合。",
            ],
        },
        "text_features": text_features,
        "market_features": market_features,
        "fusion": fusion,
        "kit": kit,
        "causal_graph": causal,
        "ml": ml,
        "llm": {
            "configured": llm_client.available(),
            "used": False,
            "model": None,
        },
        "risks": [],
        "limitations": [],
        "disclaimer": DISCLAIMER,
    }

    # 辩论：默认规则证据版；仅在显式启用且配置密钥时尝试 LLM，失败回退。
    debate = rule_debate(text_features, market_features, fusion, causal, ml)
    if use_llm and llm_client.available():
        try:
            llm_payload, meta = llm_client.generate_debate(_llm_context(data))
            debate = {
                **debate,
                **llm_payload,
                "method": f"llm-debate:{meta['model']}",
                "llm_used": True,
                "llm_model": meta["model"],
                "llm_note": "LLM 已生成并经本地结构校验；证据和数字来自系统提取，未使用未来数据。",
            }
            data["llm"]["used"] = True
            data["llm"]["model"] = meta["model"]
        except Exception as exc:  # noqa: BLE001 - 任何 LLM 失败都必须回退
            debate["llm_note"] = (
                f"LLM 调用失败，已回退规则证据辩论（{exc.__class__.__name__}）。"
                "规则版不使用外部网络，结论仍可复核。"
            )
    data["debate"] = debate

    data["risks"] = list(report["risks"]) + [
        "文本/盘面权重为先验设定，未在本报告中重新优化；不同市场状态下最优权重可能变化。",
        "ML 对照模型训练样本有限、新闻覆盖率低，滚动指标波动大，不能当作泛化准确率。",
        "事件研究只度量事件与同期异常收益的关联，不能证明因果，也无法排除其他未观测因素。",
    ]
    data["limitations"] = [
        "单只股票、本地可见的近 6 个月日线；未做跨股票面板或行业中性化。",
        "文本特征只覆盖已入库新闻/公告；未抓取的报道不会出现在样本和情绪指数里。",
        "日线为不复权数据；分红、送转等除权日可能带来价格跳变，需结合公告阅读。",
        "停牌、涨跌停、盘后固定价格交易与财报披露精确时点未单独建模。",
        "LLM 默认关闭；只有配置密钥时启用，且 LLM 输出只用于辩论文本，不改变系统计算的数字。",
    ]
    data["methodology"] = {
        "text": text_features["method"],
        "market": market_features["method"],
        "fusion": fusion["method"],
        "causal": causal["method"],
        "ml": ml.get("method"),
        "debate": debate["method"],
    }
    data["markdown"] = _markdown(data)
    return data


def _metrics_row(name: str, metrics: dict) -> str:
    return (
        f"| {name} | {metrics.get('samples', '—')} | {_fmt(metrics.get('accuracy'))} | "
        f"{_fmt(metrics.get('auc'))} | {_fmt(metrics.get('brier'))} |"
    )


def _markdown(data: dict) -> str:
    text = data["text_features"]
    market = data["market_features"]
    fusion = data["fusion"]
    kit = data["kit"]
    causal = data["causal_graph"]
    ml = data["ml"]
    debate = data["debate"]
    alignment = data["alignment"]
    mode_label = "历史回看（decision_time 截断）" if data["mode"] == "historical" else "当前快照"
    text_label = SENTIMENT_LABELS.get(text["label"], text["label"])

    lines = [
        f"# {data['name']}（{data['symbol']}）场内外综合分析报告",
        "",
        f"- 系统自动生成时间：{data['generated_at']}",
        f"- 决策时刻（decision_time）：{data['decision_time']}",
        f"- 报告模式：{mode_label}",
        f"- 融合口径：日线盘面 + 回看窗口场外文本 + 对齐 KiT（如有）；预测期限：{fusion['horizon']}",
        f"- 行情周期 / 范围：{data['period']} / {data['range']}",
        f"- 行情数据源：{data['sources']['market']}（日线来源 {data['sources']['daily']}，"
        f"is_mock={data['sources']['daily_is_mock']}）；新闻来源：{data['sources']['news']}",
        f"- 基准：沪深300（{data['sources']['benchmark']}）",
        f"- 方法版本：{data['method_version']}；{data['disclaimer']}",
        "",
        "## 1. 一页结论",
        "",
        f"- **融合结论：{fusion['label']}**；下一交易日上涨概率 **{_pct(fusion['probability_up'], 1, False)}**"
        f"（该股历史上涨基准 {_pct(fusion['base_rate_up'], 1, False)}），方向 {fusion['direction']}，"
        f"融合置信度 {fusion['confidence_label']}（{_fmt(fusion['confidence_value'], 2)}）。",
        f"- 场外文本：加权情绪指数 {text['score']:+.2f}（{text_label}，样本 {text['sample_count']} 条，"
        f"文本置信度 {_fmt(text['confidence'], 2)}）；偏多 {text['positive_news']} / 偏空 {text['negative_news']} / "
        f"中性 {text['neutral_news']}，利好事件 {text['positive_events']} / 利空事件 {text['negative_events']}。",
        f"- 场内盘面：收盘 {_fmt(market['close'])}（{market['as_of']}），1/5/20 日 "
        f"{_pct(market['returns']['1d'], 2)} / {_pct(market['returns']['5d'], 2)} / "
        f"{_pct(market['returns']['20d'], 2)}；技术综合 {market['score']:+.2f}（{market['bias']}）。",
        f"- 多空裁判：{debate['referee']['verdict']}",
        f"- 关键提醒：{fusion['scenario']}",
        f"- 辩论生成方式：{debate['method']}（LLM 已使用={debate['llm_used']}）。",
        "",
        "## 2. 时间对齐与数据口径",
        "",
        f"- 决策时刻：{data['decision_time']}；新闻只取 {alignment['news_since']} 至 {alignment['news_before']} "
        f"之间、且 ≤ decision_time 的记录。",
        f"- 新闻/公告共 {alignment['all_count']} 条：纳入 {alignment['included_count']} 条，"
        f"剔除 {alignment['excluded_count']} 条（窗口外仅作背景，或晚于决策时刻用于防未来）。",
        f"- 日线使用 {market['bars_used']} 根，最后一根为 {market['as_of']}；价格与指标只用已完成的日 K。",
        "- 对齐规则：",
    ]
    for rule in alignment["rules"]:
        lines.append(f"  - {rule}")
    lines += [
        "",
        "### 纳入结论的新闻/公告",
        "",
        "| 发布时间 | 对应交易日 | 来源 | 标题 | 情绪 | 事件 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    if alignment["included_news"]:
        for item in alignment["included_news"][:MAX_TABLE_EVENTS]:
            lines.append(
                f"| {_escape(item['time'])} | {_escape(item['effective_date'] or '—')} | "
                f"{_escape(item['source'])} | [{_escape(item['title'])}]({item['url']}) | "
                f"{SENTIMENT_LABELS.get(item['sentiment_label'], item['sentiment_label'])} "
                f"{float(item['sentiment_score'] or 0):+.2f} | {_escape('、'.join(item['events']) or '—')} |"
            )
        if len(alignment["included_news"]) > MAX_TABLE_EVENTS:
            lines.append(f"\n> 另有 {len(alignment['included_news']) - MAX_TABLE_EVENTS} 条已纳入新闻未在表中展开。")
    else:
        lines.append("| — | — | — | 窗口内没有已入库新闻/公告 | — | — |")
    future_excluded = [
        item for item in alignment["excluded_news"] if "decision_time" in str(item.get("reason"))
    ]
    if future_excluded:
        lines += [
            "",
            "### 被防未来规则剔除的新闻（示例）",
            "",
        ]
        for item in future_excluded[:5]:
            lines.append(f"- {_escape(item['time'])} · {_escape(item['title'])}（{_escape(item['reason'])}）")
    lines += [
        "",
        "## 3. 场外文本量化提取",
        "",
        f"- 方法：{text['method']}；每条新闻先沿用阶段二的规则情绪分/利好利空事件，再做时间衰减与来源加权。",
        f"- 时间衰减：半衰期 {text['half_life_hours']:.0f} 小时，最近 24 小时权重约 0.71；"
        "公告权重 1.15，标题直接出现股票名称/代码的权重 1.2。",
        f"- 文本置信度 = min(1, √(样本数/5))；样本 {text['sample_count']} 条 -> 置信度 {_fmt(text['confidence'], 2)}。",
        f"- **加权情绪指数：{text['score']:+.2f}（{text_label}）**；简单平均 {text['raw_mean_score']:+.2f}，"
        f"事件极性平衡 {text['event_balance']:+.2f}（范围 -1~+1）。",
        f"- 说明：{text['note']}",
    ]
    if text["event_types"]:
        lines += [
            "",
            "| 事件类型 | 极性 | 次数 | 平均置信度 |",
            "| --- | --- | --- | --- |",
        ]
        for event in text["event_types"]:
            lines.append(
                f"| {_escape(event['type'])} | {event['polarity']} | {event['count']} | "
                f"{_fmt(event['avg_confidence'])} |"
            )
    if text["evidence"]:
        lines += ["", "### 原文证据（可追溯）", ""]
        for event in text["evidence"][:6]:
            source = "标题" if event.get("evidence_source") == "title" else "正文"
            lines.append(
                f"- {_escape(event.get('title'))}（{_escape(event.get('published_at'))}，{source}，"
                f"{event.get('type')} / {event.get('polarity')}，置信度 {_fmt(event.get('confidence'))}）："
                f"{_escape(event.get('evidence'))}（{event.get('url')}）"
            )
    else:
        lines += ["", "- 窗口内没有可追溯的情绪事件证据。"]
    lines += [
        "",
        "## 4. 场内盘面特征",
        "",
        f"- 收盘 {_fmt(market['close'])}（as_of {market['as_of']}）；"
        f"1/3/5/10/20 日收益 {_pct(market['returns']['1d'])} / {_pct(market['returns']['3d'])} / "
        f"{_pct(market['returns']['5d'])} / {_pct(market['returns']['10d'])} / {_pct(market['returns']['20d'])}。",
        f"- MA5 / MA20 / MA60：{_fmt(market['ma5'])} / {_fmt(market['ma20'])} / {_fmt(market['ma60'])}；"
        f"MA5/MA20 偏离 {_pct(market['ma_gap_5_20']) if market['ma_gap_5_20'] is not None else '—'}，"
        f"MA20/MA60 偏离 {_pct(market['ma_gap_20_60']) if market['ma_gap_20_60'] is not None else '—'}。",
        f"- MACD DIF/DEA/HIST：{_fmt(market['macd_dif'], 4)} / {_fmt(market['macd_dea'], 4)} / "
        f"{_fmt(market['macd_hist'], 4)}；RSI14={_fmt(market['rsi14'])}。",
        f"- 量比（当日量/20 日均量）={_fmt(market['volume_ratio_20'])}；20 日波动率 "
        f"{_pct(market['volatility_20'], 2, False)}；20 日最大回撤 {_pct(market['max_drawdown_20'], 2)}；"
        f"BOLL 位置 {_fmt(market['boll_position'])}。",
        f"- 历史上涨频率（近 {market['return_days']} 个交易日）：{_pct(market['base_rate_up'], 1, False)}。",
        f"- **盘面技术综合：{market['score']:+.2f}（{market['bias']}）**；该分数只描述已完成 K 线，不是预测。",
        "",
        "| 盘面因子 | 原始值 | 信号（-1~1） | 解读 |",
        "| --- | --- | --- | --- |",
    ]
    for driver in market["drivers"]:
        lines.append(
            f"| {_escape(driver['label'])} | {_fmt(driver['value'], 4)} | {driver['signal']:+.2f} | "
            f"{_escape(driver['description'])} |"
        )
    if market["risk_flags"]:
        lines += ["", "- 风险标记：" + "；".join(market["risk_flags"])]
    lines += [
        "",
        "## 5. 融合逻辑与涨跌概率",
        "",
        "### 5.1 公式",
        "",
        "```text",
        "text_effective = text_score × text_confidence",
        "fusion_score   = Σ weight_i × score_i",
        "probability_up = sigmoid(logit(base_rate) + 1.8 × fusion_score)",
        "```",
        "",
        f"- text_score = {text['score']:+.2f}（{text_label}）；text_confidence = {_fmt(text['confidence'], 2)}；"
        f"text_effective = {fusion['text_effective_score']:+.3f}。",
        f"- market_score = {market['score']:+.2f}（{market['bias']}）。",
        f"- 历史基准上涨率 base_rate = {_pct(fusion['base_rate_up'], 1, False)}；"
        f"融合分 fusion_score = {fusion['score']:+.3f}。",
    ]
    if kit.get("used_in_conclusion"):
        case = kit.get("case") or {}
        lines.append(
            f"- 对齐 KiT：{case.get('case_id')} · {case.get('symbol')} / {case.get('period')} / "
            f"{case.get('decision_time')}，in_sample={case.get('in_sample')}，K={case.get('k_paths')}；"
            f"KiT 侧评分 {fusion['kit_score']:+.2f}。"
        )
    else:
        lines.append(f"- KiT：{kit.get('reason', '未对齐，不参与结论。')}")
    lines += [
        "",
        "| 融合因子 | 权重 | 量化值 | 贡献 |",
        "| --- | --- | --- | --- |",
    ]
    for item in fusion["contributions"]:
        lines.append(
            f"| {_escape(item['label'])} | {item['weight']:.0%} | {item['value']:+.3f} | "
            f"{item['contribution']:+.4f} |"
        )
    lines += [
        "",
        f"- **概率结果：下一交易日上涨 {_pct(fusion['probability_up'], 1, False)}，"
        f"下跌/非上涨 {_pct(fusion['probability_down'], 1, False)}；方向 {fusion['direction']}。**",
        f"- 情景标签：{fusion['label']}。{fusion['scenario']}",
        "",
        "### 5.2 为什么这样融合",
        "",
        "- 文本侧是场外信息，单条新闻噪声大、样本稀疏、时间粒度较粗，因此先乘文本置信度，再给较低权重；"
        "盘面侧是连续、同频且覆盖完整的同期数据，给较高权重。",
        "- 文本没有样本时，文本权重自动置零，只由盘面和已对齐的 KiT 决定；避免“没有新闻”被误当成“新闻中性”。",
        "- KiT 只有 symbol / period / decision_time 同时匹配时才参与；本次"
        f"{'已对齐并计入' if fusion['kit_used'] else '未对齐，权重为 0'}。",
        "- 情景标签沿用阶段三的规则矩阵（新闻情绪 × 盘面技术 / KiT），方向概率来自上述加权融合分；"
        "两者同时展示，便于看出“为什么是利好但盘面偏弱”。",
        "- 文本与盘面背离时，置信度会下降；概率是模型输出，不是收益保证。",
        "",
        "## 6. 机器学习融合对照（逻辑回归）",
        "",
    ]
    if ml.get("available"):
        walk = ml["walk_forward"]
        lines += [
            f"- 方法：{ml['method']}（标准化 + L2，批量梯度下降，固定迭代与确定性初始化）；"
            f"滚动评估为扩展窗口，最少训练 {walk.get('min_train', ml['training']['min_train'])} 条，"
            f"每步 {walk.get('step', ml['training']['step'])} 个交易日。",
            f"- 训练样本：{ml['training']['samples']} 条，{ml['training']['start']} 至 {ml['training']['end']}；"
            f"预测日 {ml['training']['prediction_date']}。",
            f"- 特征：盘面 {len(ml['feature_columns']['market'])} 个 + 文本 {len(ml['feature_columns']['text'])} 个；"
            "文本特征为最近 5 个交易日的加权情绪、新闻数与事件极性平衡。",
            f"- 滚动可用性：{'是' if ml.get('usable') else '否'}（{ml.get('usable_rule')}）。"
            + (
                ""
                if ml.get("usable")
                else " **本模型不参与方向结论，下面概率仅作方法链路诊断。**"
            ),
            "",
            "| 对照模型 | 滚动样本 | 准确率 | AUC | Brier |",
            "| --- | --- | --- | --- | --- |",
            _metrics_row("仅盘面", walk["market_only"]),
            _metrics_row("盘面 + 文本", walk["text_market"]),
            "",
            f"- 滚动评估的多数类准确率 {_fmt(walk.get('majority_accuracy'))}，整体上涨率 "
            f"{_pct(walk.get('baseline_up_rate'), 1, False)}。",
            f"- 决策日概率（诊断值，不参与结论）：仅盘面 "
            f"{_pct(ml['prediction']['market_only_probability_up'], 1, False)}；"
            f"盘面 + 文本 {_pct(ml['prediction']['text_market_probability_up'], 1, False)}。",
            f"- 文本特征覆盖率 {_pct(ml.get('text_coverage'), 1, False)}（有文本特征的训练日占比）。",
            "- 说明：" + ml.get("note", ""),
            "",
            "| 盘面+文本模型特征 | 标准化系数 |",
            "| --- | --- |",
        ]
        for item in ml["coefficients"]["text_market"]:
            lines.append(f"| {item['feature']} | {item['coefficient']:+.4f} |")
    else:
        lines += [
            f"- 是否可用：否。{ml.get('reason', '样本不足。')}",
            "- 主结论仍使用可解释融合概率；没有用 ML 结果替代。",
        ]
    lines += [
        "",
        "## 7. 多空辩论",
        "",
        f"- 生成方式：{debate['method']}；LLM 已使用={debate['llm_used']}。{debate.get('llm_note', '')}",
        "",
        f"### {debate['bull']['role']}",
        "",
        f"- 立场：{debate['bull']['stance']}",
    ]
    for point in debate["bull"]["points"]:
        lines.append(f"- **{point['claim']}**：{point['evidence']}")
    lines += [
        "",
        f"### {debate['bear']['role']}",
        "",
        f"- 立场：{debate['bear']['stance']}",
    ]
    for point in debate["bear"]["points"]:
        lines.append(f"- **{point['claim']}**：{point['evidence']}")
    lines += [
        "",
        f"### {debate['referee']['role']}",
        "",
        f"- 结论：{debate['referee']['verdict']}",
        f"- 依据：{debate['referee']['reason']}",
        "- 观察清单：",
    ]
    for item in debate["referee"]["watch"]:
        lines.append(f"  - {item}")
    lines += [
        "",
        "## 8. 事件—股价异动关联图谱（事件研究）",
        "",
        f"- 方法：{causal['method']}；{causal['note']}",
        f"- 基准：{causal['benchmark']['name']}（{causal['benchmark']['symbol']}，"
        f"可用={causal['benchmark']['available']}）。",
        f"- 汇总：窗口内 {causal['summary']['event_count']} 个事件，"
        f"|异常收益| ≥ {causal['threshold_percent']:.1f}% 的有 {causal['summary']['significant_count']} 个；"
        f"同向 {causal['summary']['same_direction_count']} 个，反向 {causal['summary']['opposite_direction_count']} 个；"
        f"平均 |异常收益| {causal['summary']['mean_abs_abnormal_return_percent']:.2f}%。",
        "",
        "| 事件时间 | 对应交易日 | 标题 | 情绪 | 事件类型 | 个股涨跌 | 基准涨跌 | 异常收益 | CAR[0,1] | 量比 | 关联判断 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    if causal["events"]:
        for event in causal["events"][:MAX_TABLE_EVENTS]:
            lines.append(
                f"| {_escape(event['published_at'])} | {event['effective_date']} | "
                f"[{_escape(event['title'])}]({event['url']}) | {event['sentiment_label']} | "
                f"{_escape('、'.join(event['event_types']))} | {event['stock_return_percent']:+.2f}% | "
                f"{event['benchmark_return_percent']:+.2f}% | {event['abnormal_return_percent']:+.2f}% | "
                f"{event['car01_percent']:+.2f}% | {_fmt(event['volume_ratio_20'])} | {event['association']} |"
            )
        if len(causal["events"]) > MAX_TABLE_EVENTS:
            lines.append(f"\n> 另有 {len(causal['events']) - MAX_TABLE_EVENTS} 个事件未在表中展开。")
    else:
        lines.append("| — | — | 窗口内没有可对齐的新闻事件 | — | — | — | — | — | — | — | — |")
    if causal["event_impact"]:
        lines += [
            "",
            "| 事件类型 | 事件数 | 平均异常收益 | 平均 CAR[0,1] | 同向占比 | 显著事件数 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in causal["event_impact"]:
            lines.append(
                f"| {_escape(item['type'])} | {item['count']} | "
                f"{item['mean_abnormal_return_percent']:+.2f}% | {item['mean_car01_percent']:+.2f}% | "
                f"{_pct(item['same_direction_ratio'], 0, False)} | {item['significant_count']} |"
            )
    lines += [
        "",
        "- 图谱边（事件 → 异动交易日）：",
    ]
    if causal["graph"]["edges"]:
        event_by_id = {node["id"]: node for node in causal["graph"]["nodes"] if node["type"] == "event"}
        market_by_id = {node["id"]: node for node in causal["graph"]["nodes"] if node["type"] == "market"}
        for edge in causal["graph"]["edges"]:
            event = event_by_id.get(edge["source"])
            market_node = market_by_id.get(edge["target"])
            if not event or not market_node:
                continue
            lines.append(
                f"  - {_escape(event['label'])} → {market_node['date']}：异常收益 "
                f"{market_node['abnormal_return_percent']:+.2f}%，{edge['association']}"
            )
    else:
        lines.append("  - 无。")
    lines += [
        "",
        "## 9. 风险、局限与复核",
        "",
        "### 风险",
        "",
    ]
    for risk in data["risks"]:
        lines.append(f"- {risk}")
    lines += ["", "### 局限", ""]
    for item in data["limitations"]:
        lines.append(f"- {item}")
    lines += [
        "",
        "### 复核",
        "",
        "- 接口：`GET /api/v1/stocks/{symbol}/fusion?period=1d&range=3M&window_hours=72&decision_time=YYYY-MM-DD HH:MM`",
        "- 本次请求：`GET /api/v1/stocks/"
        + url_quote(data["symbol"])
        + "/fusion?period="
        + data["period"]
        + "&range="
        + data["range"]
        + "&window_hours="
        + str(data["window_hours"])
        + "&decision_time="
        + url_quote(data["decision_time"])
        + "`",
        "- 复核时应同时检查：决定时刻之后的新闻是否全部剔除、日线最后一根是否 ≤ decision_time、"
        "训练标签是否只使用 decision_time 之前已知的下一交易日收益。",
        "",
        "---",
        "",
        data["disclaimer"],
    ]
    return "\n".join(lines)
