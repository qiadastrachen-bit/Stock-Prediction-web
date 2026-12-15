"""V2 P4：按统一 decision_time 生成单股自动研判报告。

报告只使用后端已验证的数据：行情/指标（真实或明确回退）、截至决策时刻的
新闻情绪/证据，以及 KiT 的固定案例状态。KiT 当前固定案例未对齐本报告时，
会显式写“不参与结论”，不伪造多路径结论。
"""

from __future__ import annotations

import math
from dataclasses import asdict
from datetime import datetime, timedelta

from app.indicators import compute_indicators
from app.intel.cleaner import CHINA_TZ
from app.intel.service import read_intel
from app.kit import OOS_DEMO_PATH, KitDemoError, load_kit_demo
from app.market.service import MarketUnavailableError, market_service
from app.market_data import RANGE_BARS, UnknownSymbolError

DISCLAIMER = "本报告为课程项目自动生成，不构成投资建议；行情为公开网页接口，新闻情绪为规则基线，KiT 为单独的历史案例。"
SENTIMENT_LABELS = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性", "no_sample": "无样本"}
NEWS_WINDOW_HOURS = 72


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CHINA_TZ)
    return parsed.astimezone(CHINA_TZ)


def _normalize_kit_symbol(value: str) -> str:
    symbol = str(value or "").strip().upper()
    if len(symbol) == 8 and symbol[:2] in {"SH", "SZ"} and symbol[2:].isdigit():
        return f"{symbol[2:]}.{symbol[:2]}"
    return symbol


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


def _fmt_pct(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number * 100:+.{digits}f}%"


def _technical_bias(row: dict) -> tuple[str, float, list[str]]:
    score = 0.0
    signals: list[str] = []
    ma5, ma20 = row.get("ma5"), row.get("ma20")
    if ma5 is not None and ma20 is not None:
        if ma5 > ma20:
            score += 0.5
            signals.append("MA5 位于 MA20 上方")
        elif ma5 < ma20:
            score -= 0.5
            signals.append("MA5 位于 MA20 下方")
        else:
            signals.append("MA5 与 MA20 重合")
    macd = row.get("macd_hist")
    if macd is not None:
        if macd > 0:
            score += 0.5
            signals.append("MACD 柱值为正")
        elif macd < 0:
            score -= 0.5
            signals.append("MACD 柱值为负")
        else:
            signals.append("MACD 柱值接近零")
    rsi = row.get("rsi14")
    if rsi is not None:
        if rsi >= 70:
            signals.append(f"RSI14={_fmt(rsi)} 位于超买区")
        elif rsi <= 30:
            signals.append(f"RSI14={_fmt(rsi)} 位于超卖区")
        else:
            signals.append(f"RSI14={_fmt(rsi)} 位于中性区")
    if score >= 0.5:
        label = "偏强"
    elif score <= -0.5:
        label = "偏弱"
    else:
        label = "中性"
    return label, score, signals


def _kit_case_view(demo: dict) -> dict:
    model = demo.get("model") or {}
    data = demo.get("data") or {}
    return {
        "case_id": demo.get("case_id"),
        "symbol": demo.get("symbol"),
        "period": demo.get("period"),
        "decision_time": demo.get("decision_time"),
        "anchor_close": demo.get("anchor_close"),
        "in_sample": bool(model.get("in_sample")),
        "training_cutoff": model.get("training_cutoff"),
        "k_paths": demo.get("k_paths"),
        "horizon_bars": demo.get("horizon_bars"),
        "steps": demo.get("steps"),
        "model": model.get("name"),
        "checkpoint": model.get("checkpoint"),
        "metrics": demo.get("metrics"),
        "labels": demo.get("labels"),
        "notice": demo.get("notice"),
        "data_repository": data.get("repository"),
        "dataset_commit": data.get("dataset_commit"),
        "computed_on": demo.get("computed_on"),
        "generated_at": demo.get("generated_at"),
    }


def _load_kit_status(symbol: str, period: str, decision_time: str) -> dict:
    cases = []
    for label, path in (("baseline", None), ("oos", OOS_DEMO_PATH)):
        try:
            cases.append((label, load_kit_demo(path)))
        except KitDemoError:
            continue
    for label, demo in cases:
        if (
            _normalize_kit_symbol(demo.get("symbol", "")) == _normalize_kit_symbol(symbol)
            and demo.get("period") == period
            and demo.get("decision_time") == decision_time
        ):
            case = _kit_case_view(demo)
            return {
                "available": True,
                "used_in_conclusion": True,
                "reason": f"KiT 已对齐：{label} 案例的 symbol / period / decision_time 与本报告一致。",
                "case": case,
                "metrics": case["metrics"],
            }
    fallback = next((demo for label, demo in cases if label == "baseline"), None)
    if fallback is None:
        fallback = next((demo for _, demo in cases), None)
    if fallback is None:
        return {
            "available": False,
            "used_in_conclusion": False,
            "reason": "没有可用的 KiT 预计算案例。",
        }
    return {
        "available": False,
        "used_in_conclusion": False,
        "reason": (
            "当前标的没有可对齐的实时/样本外 KiT 结果；页面中的 KiT 固定案例"
            f"（{fallback.get('symbol')} / {fallback.get('decision_time')}）只作为模型基线演示，"
            "未参与本报告的联合判断。"
        ),
        "reference_case": _kit_case_view(fallback),
    }


def _evidence(items: list[dict], limit: int = 6) -> list[dict]:
    seen = set()
    result = []
    for item in items:
        for event in item.get("sentiment_events", []):
            key = (event.get("type"), event.get("polarity"), event.get("evidence"))
            if key in seen:
                continue
            seen.add(key)
            result.append(
                {
                    "type": event.get("type"),
                    "polarity": event.get("polarity"),
                    "confidence": event.get("confidence"),
                    "evidence": event.get("evidence"),
                    "evidence_source": event.get("evidence_source"),
                    "title": item.get("title"),
                    "url": item.get("url"),
                    "published_at": item.get("published_at"),
                }
            )
            if len(result) >= limit:
                return result
    return result


def _kit_bias(metrics: dict) -> str:
    median = float(metrics.get("median_return") or 0.0)
    up = float(metrics.get("up_path_share") or 0.0)
    if median > 0 and up >= 0.5:
        return "偏多"
    if median < 0 and up <= 0.5:
        return "偏空"
    return "分歧"


def _fusion(market_bias: str, market_score: float, sentiment: dict, kit: dict | None = None) -> dict:
    sample_count = int(sentiment.get("sample_count") or 0)
    kit_used = bool(kit and kit.get("used_in_conclusion"))
    metrics = (kit or {}).get("metrics") or {}
    kit_bias = _kit_bias(metrics) if kit_used else None
    base = {
        "market_bias": market_bias,
        "news_label": sentiment.get("label") if sample_count else "no_sample",
        "market_score": market_score,
        "sentiment_score": sentiment.get("score"),
        "used_kits": kit_used,
        "kit_bias": kit_bias,
    }
    if sample_count == 0:
        base.update(
            label="新闻样本不足",
            scenario=(
                "窗口内没有入库新闻，无法形成新闻与 KiT/技术面的联合判断；"
                + ("只展示 KiT 分布与技术面状态。" if kit_used else "只展示技术面状态。")
            ),
        )
        return base
    news_label = sentiment.get("label") or "neutral"
    base["news_label"] = news_label
    bullish = news_label == "bullish"
    bearish = news_label == "bearish"
    if kit_used:
        if news_label == "bullish":
            if kit_bias == "偏多":
                label, scenario = "同向偏多（新闻与KiT共振）", "KiT 多路径偏多、新闻情绪偏多，两者同向共振；仍需结合路径分散度与事件兑现观察。"
            elif kit_bias == "偏空":
                label, scenario = "新闻偏多但KiT偏空", "新闻情绪偏多，但 KiT 中位路径偏空；可能存在预期差或利好提前消化。"
            else:
                label, scenario = "新闻偏多、KiT路径分歧", "新闻情绪偏多，但 KiT 路径样本方向分歧；单一方向信号不足。"
        elif news_label == "bearish":
            if kit_bias == "偏多":
                label, scenario = "新闻偏空但KiT偏多", "新闻情绪偏空，但 KiT 多路径偏多；关注利空是否已被消化以及路径分歧。"
            elif kit_bias == "偏空":
                label, scenario = "同向偏空（新闻与KiT共振）", "KiT 多路径偏空、新闻情绪偏空，两者同向共振；风险控制优先。"
            else:
                label, scenario = "新闻偏空、KiT路径分歧", "新闻情绪偏空，但 KiT 路径样本方向分歧；单一方向信号不足。"
        else:
            if kit_bias == "偏多":
                label, scenario = "新闻中性、KiT偏多", "新闻情绪整体中性，但 KiT 多路径偏多；关注路径分散度和后续事件。"
            elif kit_bias == "偏空":
                label, scenario = "新闻中性、KiT偏空", "新闻情绪整体中性，但 KiT 多路径偏空；注意下行风险。"
            else:
                label, scenario = "新闻中性、KiT路径分歧", "新闻情绪中性，KiT 路径样本方向也分歧；当前信号不足。"
        base.update(label=label, scenario=scenario)
        return base
    strong = market_bias == "偏强"
    weak = market_bias == "偏弱"
    if strong and bullish:
        label = "同向偏多"
        scenario = "技术面偏强，新闻情绪偏多，两者同向共振；需继续观察量能与事件兑现。"
    elif strong and bearish:
        label = "利空但盘面偏强"
        scenario = "新闻情绪偏空但技术面偏强，可能是利空已被消化，或存在预期差；不要只看单边。"
    elif weak and bullish:
        label = "利好但盘面偏弱"
        scenario = "新闻情绪偏多但技术面偏弱，可能是利好提前消化，或市场暂不认可；注意冲高回落风险。"
    elif weak and bearish:
        label = "同向偏空"
        scenario = "技术面偏弱，新闻情绪偏空，两者同向共振；控制风险优先，避免把反弹当反转。"
    elif news_label == "neutral" and market_bias != "中性":
        label = f"技术面{market_bias}、新闻中性"
        scenario = f"新闻情绪整体中性，技术面{market_bias}；等待新的基本面或量价信号。"
    elif market_bias == "中性" and news_label != "neutral":
        label = f"新闻{SENTIMENT_LABELS.get(news_label, news_label)}、技术面中性"
        scenario = "新闻有方向，但技术面尚未给出明确确认，按事件驱动和风险控制对待。"
    else:
        label = "信号不足"
        scenario = "新闻情绪和技术面都接近中性，当前不足以判断方向。"
    base.update(label=label, scenario=scenario)
    return base


def _markdown(report: dict) -> str:
    quote = report["market"]
    technical = report["technical"]
    news = report["news"]
    sentiment = news["sentiment"]
    kit = report["kit"]
    fusion = report["fusion"]
    is_historical = report.get("mode") == "historical"
    price_label = "决策时刻价" if is_historical else "最新价"
    decision_source = "请求指定的历史时点" if is_historical else "最近报价时间"
    lines = [
        f"# {report['name']}（{report['symbol']}）综合研判报告",
        "",
        f"- 生成时间：{report['generated_at']}",
        f"- 决策时刻（decision_time）：{report['decision_time']}",
        f"- 周期 / 范围：{report['period']} / {report['range']}",
        f"- 报告模式：{'历史回看（decision_time 截断）' if is_historical else '当前快照'}",
        f"- 行情数据源：{report['sources']['market']}（is_mock={report['sources']['market_is_mock']}）",
        f"- 新闻数据：已入库新闻/公告，窗口 {report['news']['window_hours']} 小时",
        f"- 报告口径：{report['disclaimer']}",
        "",
        "## 1. 标的与口径",
        f"- {report['name']}（{report['symbol']}），{price_label} {_fmt(quote['price'])}，"
        f"涨跌 {_fmt(quote['change_percent'])}%。",
        f"- 决策时刻取{decision_source}；新闻只取 published_at ≤ decision_time 的记录。",
        f"- 行情范围：{report['range']}，实际用于指标的 K 线数：{report['technical']['bars_used']}。",
        "",
        "## 2. 行情与技术指标",
        f"- {price_label}：{_fmt(quote['price'])}，涨跌幅：{_fmt(quote['change_percent'])}%；报价时间：{quote['updated_at']}。",
        f"- MA5 / MA20 / MA60：{_fmt(technical['ma5'])} / {_fmt(technical['ma20'])} / {_fmt(technical['ma60'])}。",
        f"- MACD DIF / DEA / HIST：{_fmt(technical['macd_dif'])} / {_fmt(technical['macd_dea'])} / {_fmt(technical['macd_hist'])}。",
        f"- RSI14：{_fmt(technical['rsi14'])}；BOLL 上/中/下：{_fmt(technical['boll_upper'])} / {_fmt(technical['boll_mid'])} / {_fmt(technical['boll_lower'])}。",
        f"- 技术面状态：{technical['bias']}（信号分 {_fmt(technical['score'])}）。",
        "- 技术面只描述已完成的 K 线状态，不把技术指标当成未来收益预测。",
        "",
        "## 3. 新闻情绪、事件与证据",
        f"- 窗口内样本：{sentiment['sample_count']} 条；情绪指数：{_fmt(sentiment['score'])}（{SENTIMENT_LABELS.get(sentiment['label'], sentiment['label'])}）。",
        f"- 偏多 / 偏空 / 中性报道：{sentiment['bullish']} / {sentiment['bearish']} / {sentiment['neutral']}；"
        f"利好事件 {sentiment['positive_events']} 个，利空事件 {sentiment['negative_events']} 个。",
        f"- 方法：{sentiment['method']}；有正负事件并存时保留两者，不只按条数判断。",
    ]
    if news["evidence"]:
        for event in news["evidence"]:
            source = "标题" if event["evidence_source"] == "title" else "正文"
            lines.append(
                f"- 证据（{event['type']} / {event['polarity']}，{event['title']}，{event['published_at']}，{source}）："
                f"{event['evidence']}（{event['url']}）"
            )
    else:
        lines.append("- 当前窗口内没有可追溯的情绪事件证据。")
    if kit.get("used_in_conclusion"):
        case = kit.get("case") or {}
        metrics = case.get("metrics") or {}
        lines += [
            "",
            "## 4. KiT 多路径",
            "- 是否参与结论：是。",
            f"- 对齐案例：{case.get('case_id')} · {case.get('symbol')} / {case.get('period')} / "
            f"{case.get('decision_time')}；in_sample={case.get('in_sample')}，K={case.get('k_paths')}，"
            f"horizon={case.get('horizon_bars')} bars。",
            f"- 预测收益：均值 {_fmt_pct(metrics.get('mean_return'))}、中位 {_fmt_pct(metrics.get('median_return'))}；"
            f"上涨路径 {_fmt_pct(metrics.get('up_path_share'))}；q05–q95 "
            f"{_fmt_pct(metrics.get('return_q05'))} ~ {_fmt_pct(metrics.get('return_q95'))}。",
            f"- 模型：{case.get('model')}；数据来源：{case.get('data_repository')}（{case.get('dataset_commit')}）；"
            f"训练截止 {case.get('training_cutoff')}。",
            f"- 说明：{case.get('notice') or '样本外历史案例；单一案例不构成泛化证明。'}",
            f"- {kit.get('reason', '')}",
        ]
    else:
        lines += [
            "",
            "## 4. KiT 多路径",
            "- 是否参与结论：否。",
            f"- {kit.get('reason', '当前没有可用的 KiT 结果。')}",
        ]
        reference = kit.get("reference_case")
        if reference:
            lines.append(
                f"- 参考固定案例：{reference.get('symbol')} / {reference.get('period')} / "
                f"{reference.get('decision_time')}，K={reference.get('k_paths')}，"
                f"样本内={reference.get('in_sample')}，训练截止 {reference.get('training_cutoff')}。"
            )
    lines += [
        "",
        "## 5. 对齐与联合解读",
        f"- 对齐窗口：{report['alignment']['news_since']} 至 {report['alignment']['news_before']}；"
        f"使用 {report['alignment']['news_sample_count']} 条新闻；不使用未来新闻。",
    ]
    if kit.get("used_in_conclusion"):
        kit_horizon = (kit.get("case") or {}).get("horizon_bars")
        lines += [
            f"- 盘面侧（KiT 多路径，同一 decision_time 向后推 {kit_horizon} bars）：{fusion.get('kit_bias')}；"
            f"新闻侧：{SENTIMENT_LABELS.get(fusion['news_label'], fusion['news_label'])}。",
            f"- 技术指标背景：{technical['bias']}（只描述决策时刻前已完成的 K 线，非未来预测）。",
            f"- 联合情景：{fusion['label']}。{fusion['scenario']}",
        ]
    else:
        lines += [
            f"- 盘面侧（技术指标现状）：{fusion['market_bias']}；"
            f"新闻侧：{SENTIMENT_LABELS.get(fusion['news_label'], fusion['news_label'])}。",
            f"- 联合情景：{fusion['label']}。{fusion['scenario']}",
            "- 由于 KiT 当前没有与当前标的对齐的可用结果，本报告的联合情景不等于完整的“KiT + 新闻”融合判断。",
        ]
    lines += [
        "",
        "## 6. 结论与风险",
        f"- 当前可复核结论：{fusion['label']}；{fusion['scenario']}",
        "- 主要风险：新闻为规则词典/事件模板基线，可能误判反讽、否定和长文本语境；技术面不等于未来走势。",
        "- 数据口径：公开网页行情，可能延迟或中断；新闻窗口不足时结论应视为信息不足。",
        f"- {report['disclaimer']}",
        "",
        "## 7. 方法与局限",
        "- 行情与指标：新浪公开 A 股接口（失败时按页面标识回退）；指标由后端 MA/MACD/RSI/BOLL 计算。",
        "- 新闻：东方财富/巨潮已入库内容；情绪为确定性规则基线，证据均为原文子串或标题子串。",
    ]
    if kit.get("used_in_conclusion"):
        case = kit.get("case") or {}
        lines.append(
            f"- KiT：与报告同一 decision_time 对齐的预计算样本外案例"
            f"（K={case.get('k_paths')}，horizon={case.get('horizon_bars')} bars）；未使用未来实际值。"
        )
    else:
        lines.append("- KiT：固定历史案例，样本内；未为当前标的运行实时预测。")
    lines.append("- 对齐：只使用 decision_time 之前、窗口内的新闻；未使用未来 K 线。")
    return "\n".join(lines)


def build_report(
    symbol: str,
    period: str = "1d",
    range_key: str = "3M",
    window_hours: int = NEWS_WINDOW_HOURS,
    decision_time: str | None = None,
) -> dict:
    if period not in RANGE_BARS:
        raise ValueError("period 仅支持 1d 或 30m")
    if range_key not in RANGE_BARS[period]:
        raise ValueError("range 仅支持 1M、3M 或 6M")
    if not 1 <= window_hours <= 720:
        raise ValueError("window_hours 仅支持 1 到 720")

    override_at = _parse(decision_time) if decision_time else None
    if decision_time and override_at is None:
        raise ValueError("decision_time 无法识别，格式应为 YYYY-MM-DD HH:MM。")
    quote_result = None
    quote = None
    if override_at is None:
        quote_result = market_service.quote(symbol)
        quote = quote_result.data
        decision_at = _parse(quote.updated_at) or _parse(quote.session_date) or datetime.now(CHINA_TZ)
    else:
        decision_at = override_at
    if (period == "1d" and range_key in {"1M", "3M"}) or override_at is not None:
        context_range = "6M"
    else:
        context_range = range_key
    history_result = market_service.history(symbol, context_range, period)
    points = list(history_result.data.points)
    if override_at is not None:
        points = [p for p in points if (_parse(p.time) is not None and _parse(p.time) <= override_at)]
        if not points:
            raise ValueError("decision_time 之前没有可用的 K 线。")
    rows = compute_indicators(points)[-RANGE_BARS[period][range_key] :]

    decision_time = decision_at.strftime("%Y-%m-%d %H:%M")
    since = (decision_at - timedelta(hours=window_hours)).strftime("%Y-%m-%d %H:%M")
    news_data = read_intel(
        symbol,
        source="all",
        sort="hot",
        scope="all",
        before=decision_time,
        since=since,
    )
    sentiment = news_data["sentiment_index"]
    news = {
        "window_hours": window_hours,
        "sample_count": sentiment["sample_count"],
        "sentiment": sentiment,
        "items": [
            {
                "id": item["id"],
                "title": item["title"],
                "source": item["source_label"],
                "published_at": item["published_at"],
                "sentiment_score": item["sentiment_score"],
                "sentiment_label": item["sentiment_label"],
                "events": [
                    {"type": event["type"], "polarity": event["polarity"]}
                    for event in item.get("sentiment_events", [])
                ],
            }
            for item in news_data["items"][:8]
        ],
        "evidence": _evidence(news_data["items"]),
    }
    latest = rows[-1] if rows else {}
    technical_bias, technical_score, signals = _technical_bias(latest)
    technical = {
        "bias": technical_bias,
        "score": technical_score,
        "signals": signals,
        "as_of": points[-1].time if points else "",
        "bars_used": len(rows),
        "ma5": latest.get("ma5"),
        "ma10": latest.get("ma10"),
        "ma20": latest.get("ma20"),
        "ma60": latest.get("ma60"),
        "macd_dif": latest.get("macd_dif"),
        "macd_dea": latest.get("macd_dea"),
        "macd_hist": latest.get("macd_hist"),
        "rsi14": latest.get("rsi14"),
        "boll_mid": latest.get("boll_mid"),
        "boll_upper": latest.get("boll_upper"),
        "boll_lower": latest.get("boll_lower"),
        "volume_ma5": latest.get("volume_ma5"),
        "volume_ma20": latest.get("volume_ma20"),
    }
    kit = _load_kit_status(symbol, period, decision_time)
    fusion = _fusion(technical_bias, technical_score, sentiment, kit)
    generated_at = datetime.now(CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")
    mode = "historical" if override_at is not None else "current"
    market_source = history_result.meta.source
    market_is_mock = history_result.meta.is_mock
    if override_at is None:
        market_payload = asdict(quote)
        report_symbol = quote.symbol
        report_name = quote.name
        quote_source = quote_result.meta.source
        quote_is_mock = quote_result.meta.is_mock
        market_cached = quote_result.meta.cached
        market_stale = quote_result.meta.stale
    else:
        last = points[-1]
        previous = points[-2] if len(points) > 1 else last
        change = last.close - previous.close
        change_percent = (change / previous.close * 100) if previous.close else 0.0
        report_symbol = history_result.data.symbol
        report_name = history_result.data.name
        market_payload = {
            "symbol": report_symbol,
            "name": report_name,
            "price": last.close,
            "change": change,
            "change_percent": change_percent,
            "updated_at": last.time,
            "session_date": last.time,
        }
        quote_source = market_source
        quote_is_mock = market_is_mock
        market_cached = history_result.meta.cached
        market_stale = history_result.meta.stale
    kit_risk = (
        "KiT 为生成式多路径、样本外单一历史案例，不代表未来保证。"
        if kit.get("used_in_conclusion")
        else "KiT 固定案例未与当前标的/决策时刻对齐，本报告没有把 KiT 指标混入结论。"
    )
    report = {
        "generated_at": generated_at,
        "decision_time": decision_time,
        "symbol": report_symbol,
        "name": report_name,
        "period": period,
        "range": range_key,
        "mode": mode,
        "sources": {
            "market": market_source,
            "market_is_mock": market_is_mock,
            "quote": quote_source,
            "quote_is_mock": quote_is_mock,
            "news": "ashare-intel",
            "kit": "kit-precomputed",
        },
        "market": {
            "symbol": market_payload["symbol"],
            "name": market_payload["name"],
            "price": market_payload["price"],
            "change": market_payload["change"],
            "change_percent": market_payload["change_percent"],
            "updated_at": market_payload["updated_at"],
            "session_date": market_payload["session_date"],
            "source": quote_source,
            "is_mock": quote_is_mock,
            "cached": market_cached,
            "stale": market_stale,
        },
        "technical": technical,
        "news": news,
        "kit": kit,
        "alignment": {
            "decision_time": decision_time,
            "news_since": since,
            "news_before": decision_time,
            "news_sample_count": sentiment["sample_count"],
        },
        "fusion": fusion,
        "risks": [
            "新闻情绪来自规则词典/事件模板，可能误读反讽、否定和长文本语境。",
            "技术指标描述现状，不是未来价格预测。",
            kit_risk,
            "公开网页行情可能延迟、限流或失败，失败时页面会显示模拟回退标识。",
        ],
        "disclaimer": DISCLAIMER,
    }
    report["markdown"] = _markdown(report)
    return report


def _series_label(score: float) -> str:
    if score >= 0.15:
        return "bullish"
    if score <= -0.15:
        return "bearish"
    return "neutral"


def build_alignment(
    symbol: str,
    period: str = "1d",
    range_key: str = "3M",
    window_hours: int = NEWS_WINDOW_HOURS,
    decision_time: str | None = None,
) -> dict:
    """Build the visible decision_time alignment table for a stock.

    The report remains the conclusion layer. This object exposes all stored
    news rows so the page can show which ones are inside the decision window
    and which are excluded (older than the window or later than decision_time).
    """
    report = build_report(
        symbol,
        period=period,
        range_key=range_key,
        window_hours=window_hours,
        decision_time=decision_time,
    )
    all_news = read_intel(symbol, source="all", sort="time", scope="all")
    decision_at = _parse(report["decision_time"])
    since_at = _parse(report["alignment"]["news_since"])
    daily_returns: dict[str, float] = {}
    try:
        daily_points = list(market_service.history(symbol, "6M", "1d").data.points)
    except (UnknownSymbolError, MarketUnavailableError, ValueError):
        daily_points = []
    previous_close = None
    for point in daily_points:
        point_date = point.time[:10]
        if previous_close:
            daily_returns[point_date] = (point.close - previous_close) / previous_close * 100
        previous_close = point.close
    rows = []
    series_map: dict[str, list[dict]] = {}
    for item in all_news["items"]:
        published = _parse(item.get("published_at"))
        included = False
        if published is None:
            reason = "时间无法解析，不作为结论依据"
        elif decision_at is not None and published > decision_at:
            reason = "晚于 decision_time（不纳入，防未来）"
        elif since_at is not None and published < since_at:
            reason = "早于回看窗口（仅作背景）"
        elif decision_at is not None and since_at is not None:
            included = True
            reason = "纳入回看窗口"
        else:
            reason = "时间口径不完整"
        events = [
            {
                "type": event.get("type"),
                "polarity": event.get("polarity"),
                "confidence": event.get("confidence"),
                "evidence": event.get("evidence"),
                "evidence_source": event.get("evidence_source"),
            }
            for event in item.get("sentiment_events", [])
        ]
        rows.append(
            {
                "id": item.get("id"),
                "time": item.get("published_at"),
                "type": "公告" if item.get("source") == "cninfo_ann" else "新闻",
                "source": item.get("source"),
                "source_label": item.get("source_label"),
                "title": item.get("title"),
                "url": item.get("url"),
                "sentiment_score": item.get("sentiment_score"),
                "sentiment_label": item.get("sentiment_label"),
                "events": events,
                "included": included,
                "reason": reason,
                "daily_return_percent": (
                    round(daily_returns[published.strftime("%Y-%m-%d")], 4)
                    if (
                        published is not None
                        and decision_at is not None
                        and published.date() < decision_at.date()
                        and published.strftime("%Y-%m-%d") in daily_returns
                    )
                    else None
                ),
            }
        )
        if published is not None and decision_at is not None and published <= decision_at:
            date_key = published.strftime("%Y-%m-%d")
            series_map.setdefault(date_key, []).append(
                {
                    "score": float(item.get("sentiment_score") or 0.0),
                    "positive_events": sum(
                        1 for event in item.get("sentiment_events", []) if event.get("polarity") == "positive"
                    ),
                    "negative_events": sum(
                        1 for event in item.get("sentiment_events", []) if event.get("polarity") == "negative"
                    ),
                }
            )
    rows.sort(key=lambda row: (_parse(row["time"]) or datetime.min.replace(tzinfo=CHINA_TZ)))
    series = []
    for date_key in sorted(series_map)[-30:]:
        points = series_map[date_key]
        score = sum(point["score"] for point in points) / len(points) if points else 0.0
        series.append(
            {
                "date": date_key,
                "score": round(score, 6),
                "label": _series_label(score),
                "sample_count": len(points),
                "positive_events": sum(point["positive_events"] for point in points),
                "negative_events": sum(point["negative_events"] for point in points),
            }
        )
    counts = {
        "all": len(rows),
        "included": sum(1 for row in rows if row["included"]),
        "excluded": sum(1 for row in rows if not row["included"]),
    }
    included_news_by_date: dict[str, list[dict]] = {}
    for row in rows:
        if not row["included"]:
            continue
        row_time = _parse(row["time"])
        if row_time is None:
            continue
        included_news_by_date.setdefault(row_time.strftime("%Y-%m-%d"), []).append(
            {
                "title": row["title"],
                "time": row["time"],
                "url": row["url"],
                "sentiment_label": row["sentiment_label"],
                "sentiment_score": row["sentiment_score"],
            }
        )
    decision_date = decision_at.strftime("%Y-%m-%d") if decision_at else None
    include_decision_date = bool(decision_at and decision_at.hour >= 15)
    visible_daily = [
        point
        for point in daily_points
        if decision_date is None
        or point.time[:10] < decision_date
        or (include_decision_date and point.time[:10] == decision_date)
    ]
    market_series = [
        {
            "date": point.time[:10],
            "close": round(point.close, 4),
            "change_percent": (
                round(daily_returns[point.time[:10]], 4)
                if point.time[:10] in daily_returns
                else None
            ),
            "events": included_news_by_date.get(point.time[:10], []),
        }
        for point in visible_daily[-60:]
    ]
    kit = report["kit"]
    return {
        "symbol": report["symbol"],
        "name": report["name"],
        "period": period,
        "range": range_key,
        "mode": report["mode"],
        "decision_time": report["decision_time"],
        "window_hours": window_hours,
        "since": report["alignment"]["news_since"],
        "as_of": {
            "market": report["technical"]["as_of"],
            "news": report["alignment"]["news_before"],
            "kit": (kit.get("case") or {}).get("decision_time") if kit.get("used_in_conclusion") else None,
        },
        "sources": report["sources"],
        "technical": report["technical"],
        "sentiment": report["news"]["sentiment"],
        "kit": kit,
        "counts": counts,
        "sentiment_series": series,
        "rows": rows,
        "market_series": market_series,
    }
