"""多角色证据辩论：多头分析师 vs 空头分析师 + 裁判/风控。

规则版只从已经算出的文本证据、盘面信号、融合概率和风险标记里取论据，
不为辩论编造新事实。配置 LLM 后可在此基础上替换为 LLM 辩论。
"""

from __future__ import annotations

DEBATE_METHOD = "evidence-debate-v1"
LLM_FALLBACK_NOTE = (
    "未配置 LLM_API_KEY（或未启用 LLM），本辩论由确定性证据规则生成；"
    "配置 OpenAI 兼容接口后会自动调用并由本地校验兜底。"
)


def _pct(value, digits: int = 1, signed: bool = True) -> str:
    if value is None:
        return "—"
    number = float(value) * 100
    return f"{number:+.{digits}f}%" if signed else f"{number:.{digits}f}%"


def _num(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def _add(points: list[dict], claim: str, evidence: str) -> None:
    if claim and evidence:
        points.append({"claim": claim, "evidence": evidence})


def rule_debate(text: dict, market: dict, fusion: dict, causal: dict, ml: dict) -> dict:
    bull: list[dict] = []
    bear: list[dict] = []

    # 1) 文本侧证据
    positive_evidence = [
        event for event in (text.get("evidence") or []) if event.get("polarity") == "positive"
    ]
    negative_evidence = [
        event for event in (text.get("evidence") or []) if event.get("polarity") == "negative"
    ]
    for event in positive_evidence[:2]:
        _add(
            bull,
            f"场外事件：{event.get('type')}（{event.get('title')}）",
            f"原文证据：{event.get('evidence')}（{event.get('published_at')}）",
        )
    for event in negative_evidence[:2]:
        _add(
            bear,
            f"场外风险事件：{event.get('type')}（{event.get('title')}）",
            f"原文证据：{event.get('evidence')}（{event.get('published_at')}）",
        )

    sample_count = int(text.get("sample_count") or 0)
    score = float(text.get("score") or 0.0)
    if sample_count == 0:
        _add(bull, "文本侧没有样本", "回看窗口内没有已入库新闻/公告，多头无法从文本侧提出可追溯论据。")
        _add(bear, "文本侧没有样本", "回看窗口内没有已入库新闻/公告，空头也无法从文本侧提出可追溯论据。")
    elif score > 0.05:
        _add(
            bull,
            f"文本情绪偏多：加权指数 {score:+.2f}",
            f"样本 {sample_count} 条，偏多 {text.get('positive_news')} / 偏空 {text.get('negative_news')}；"
            f"文本置信度 {_num(text.get('confidence'), 2)}，利好事件 {text.get('positive_events')} / "
            f"利空事件 {text.get('negative_events')}。",
        )
    elif score < -0.05:
        _add(
            bear,
            f"文本情绪偏空：加权指数 {score:+.2f}",
            f"样本 {sample_count} 条，偏空 {text.get('negative_news')} / 偏多 {text.get('positive_news')}；"
            f"文本置信度 {_num(text.get('confidence'), 2)}，利空事件 {text.get('negative_events')}。",
        )
    else:
        _add(
            bear,
            "文本侧未形成明确利好",
            f"加权情绪仅 {score:+.2f}（中性区），偏多 {text.get('positive_news')} / "
            f"偏空 {text.get('negative_news')}，不足以单独支撑方向。",
        )

    # 2) 盘面侧信号
    drivers = market.get("drivers") or []
    positive_drivers = [item for item in drivers if item.get("tone") == "positive"]
    negative_drivers = [item for item in drivers if item.get("tone") == "negative"]
    for driver in positive_drivers[:2]:
        _add(bull, f"盘面信号：{driver.get('label')}偏强", f"{driver.get('description')}（信号 {driver.get('signal'):+.2f}）")
    for driver in negative_drivers[:2]:
        _add(bear, f"盘面压力：{driver.get('label')}偏弱", f"{driver.get('description')}（信号 {driver.get('signal'):+.2f}）")
    if not positive_drivers and not negative_drivers:
        _add(bull, "盘面信号中性", f"技术面综合评分 {market.get('score'):+.2f}，未出现明确方向。")
        _add(bear, "盘面信号中性", f"技术面综合评分 {market.get('score'):+.2f}，未出现明确方向。")

    # 3) 融合概率
    probability = fusion.get("probability_up")
    base_rate = fusion.get("base_rate_up") or 0.5
    if probability is not None:
        if probability >= base_rate:
            _add(
                bull,
                f"融合模型给出上涨概率 {probability * 100:.1f}%",
                f"高于该股近 {market.get('return_days')} 个交易日的历史上涨频率 {base_rate * 100:.1f}%；"
                f"融合分 {fusion.get('score'):+.3f}。",
            )
        else:
            _add(
                bear,
                f"融合模型给出上涨概率 {probability * 100:.1f}%",
                f"低于该股历史上涨频率 {base_rate * 100:.1f}%；融合分 {fusion.get('score'):+.3f}。",
            )

    # 4) 风险、样本与背离
    confidence = float(fusion.get("confidence_value") or 0.0)
    if sample_count < 3 or float(text.get("confidence") or 0.0) < 0.6:
        _add(
            bear,
            "文本样本偏少，结论对单条新闻敏感",
            f"窗口内仅 {sample_count} 条文本、文本置信度 {_num(text.get('confidence'), 2)}；"
            "单条公告或转载可能改变情绪指数。",
        )
    label = str(fusion.get("label") or "")
    market_bias = market.get("bias")
    text_label = text.get("label")
    if ("利好但盘面偏弱" in label) or (text_label == "bullish" and market_bias == "偏弱"):
        _add(
            bear,
            "文本与盘面背离：利好没有被盘面确认",
            f"文本侧 {score:+.2f} 偏多，但盘面综合 {market.get('score'):+.2f} 偏弱；"
            "可能是利好提前消化或市场不认可，需防冲高回落。",
        )
    elif ("利空但盘面偏强" in label) or (text_label == "bearish" and market_bias == "偏强"):
        _add(
            bull,
            "文本与盘面背离：利空可能已被消化",
            f"文本侧 {score:+.2f} 偏空，但盘面综合 {market.get('score'):+.2f} 偏强；"
            "空头需警惕利空钝化后的修复。",
        )
    for flag in (market.get("risk_flags") or [])[:2]:
        _add(bear, "波动/交易风险", flag)
    if ml.get("available") and ml.get("usable"):
        ml_probability = (ml.get("prediction") or {}).get("text_market_probability_up")
        if ml_probability is not None:
            if ml_probability >= 0.55:
                _add(
                    bull,
                    f"ML 对照模型上涨概率 {ml_probability * 100:.1f}%",
                    "盘面+文本逻辑回归的决策日概率偏多；该模型仅作对照，训练样本有限。",
                )
            elif ml_probability <= 0.45:
                _add(
                    bear,
                    f"ML 对照模型上涨概率 {ml_probability * 100:.1f}%",
                    "盘面+文本逻辑回归的决策日概率偏空；该模型仅作对照，训练样本有限。",
                )

    if not bull:
        _add(bull, "多头证据不足", "当前窗口没有找到能支持上涨的可追溯证据，多头不强行给出结论。")
    if not bear:
        _add(bear, "空头证据不足", "当前窗口没有找到能支持下跌的可追溯证据，空头不强行给出结论。")

    # 裁判
    same_direction = text_label == "bullish" and market_bias == "偏强" or (
        text_label == "bearish" and market_bias == "偏弱"
    )
    divergence = text_label in {"bullish", "bearish"} and not same_direction
    if sample_count == 0:
        agreement = "文本侧无样本，结论主要来自盘面"
    elif same_direction:
        agreement = "文本与盘面同向"
    elif divergence:
        agreement = "文本与盘面背离"
    else:
        agreement = "文本中性，盘面主导"
    watch: list[str] = []
    if market.get("ma20") is not None:
        watch.append(f"下一交易日能否守住 MA20（{_num(market.get('ma20'), 2)}）并放量确认")
    for flag in (market.get("risk_flags") or [])[:1]:
        watch.append(flag)
    watch.append("窗口内事件的后续公告与兑现情况")
    if ml.get("available") and ml.get("usable"):
        watch.append("ML 对照概率与可解释融合概率是否继续一致")
    verdict = (
        f"{label or '信号不足'}；方向 {fusion.get('direction')}，下一交易日上涨概率 "
        f"{(probability or 0) * 100:.1f}%（历史上涨基准 {base_rate * 100:.1f}%），"
        f"融合置信度 {confidence * 100:.0f}%。"
    )
    reason = (
        f"文本侧加权情绪 {score:+.2f}（样本 {sample_count} 条，置信度 {_num(text.get('confidence'), 2)}），"
        f"盘面侧综合 {market.get('score'):+.2f}（{market_bias}），{agreement}。"
        "主结论使用预先设定权重的可解释融合；ML 仅作对照。"
    )
    return {
        "method": DEBATE_METHOD,
        "llm_used": False,
        "llm_model": None,
        "llm_note": LLM_FALLBACK_NOTE,
        "bull": {"role": "多头分析师", "stance": "尽可能找出支持上涨的可追溯证据", "points": bull[:4]},
        "bear": {"role": "空头分析师", "stance": "尽可能找出支持下跌或需要警惕的证据", "points": bear[:4]},
        "referee": {
            "role": "裁判 / 风控",
            "verdict": verdict,
            "reason": reason,
            "watch": watch[:4],
        },
    }
