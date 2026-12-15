"""规则版新闻情绪、事件与证据分析。

V2 P2 的确定性基线：金融词典 + 否定/程度词 + 事件模板。
不调用 LLM，不生成原文中不存在的证据；后续可在此基础上增加可选的 LLM 增强。
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Iterable

METHOD = "rule-lexicon-event-v1"
LABEL_THRESHOLD = 0.15
TITLE_WEIGHT = 1.35
EVENT_BIAS = 0.8
MAX_EVIDENCE_CHARS = 180

# 长词优先，避免“业绩预增”和“预增”重复计分。
_LEXICON: tuple[tuple[str, float], ...] = (
    ("终止减持", 1.6),
    ("不再减持", 1.3),
    ("业绩预增", 1.6),
    ("净利润同比增长", 1.6),
    ("净利润增长", 1.2),
    ("扭亏为盈", 1.6),
    ("股份回购", 1.5),
    ("回购股份", 1.4),
    ("拟回购", 1.2),
    ("终止增持", -1.2),
    ("放弃增持", -1.2),
    ("业绩预亏", -1.6),
    ("净利润同比下降", -1.6),
    ("净利润下降", -1.2),
    ("亏损扩大", -1.4),
    ("商誉减值", -1.0),
    ("计提减值", -0.8),
    ("分派现金红利", 1.0),
    ("现金红利", 0.9),
    ("预增", 1.1),
    ("预亏", -1.2),
    ("增长", 0.9),
    ("盈利", 0.8),
    ("扭亏", 1.2),
    ("减亏", 1.0),
    ("回购", 1.0),
    ("增持", 0.9),
    ("减持", -1.0),
    ("中标", 1.2),
    ("签约", 0.7),
    ("签订", 0.6),
    ("获批", 1.1),
    ("分红", 0.8),
    ("派息", 0.8),
    ("上调", 0.7),
    ("下调", -0.7),
    ("改善", 0.7),
    ("利好", 0.9),
    ("突破", 0.6),
    ("新高", 0.7),
    ("亏损", -1.2),
    ("下降", -0.7),
    ("下滑", -0.7),
    ("处罚", -1.0),
    ("罚款", -1.0),
    ("立案", -1.4),
    ("调查", -0.8),
    ("诉讼", -0.7),
    ("仲裁", -0.6),
    ("违约", -1.0),
    ("退市", -1.4),
    ("风险警示", -1.1),
    ("冻结", -0.8),
    ("质押", -0.4),
    ("终止", -0.7),
    ("取消", -0.6),
    ("低于预期", -1.1),
    ("不及预期", -1.1),
    ("违规", -0.9),
    ("监管函", -0.9),
    ("问询", -0.3),
    ("减值", -0.6),
    ("资金占用", -0.9),
    ("净流出", -0.6),
    ("解禁", -0.4),
    ("爆雷", -1.4),
)
_LEXICON_SORTED = tuple(sorted(_LEXICON, key=lambda entry: len(entry[0]), reverse=True))

_NEGATION_PHRASES = (
    "没有",
    "未能",
    "无法",
    "并未",
    "尚未",
    "不再",
    "不存在",
    "否认",
    "并非",
    "不能",
    "不会",
    "未出现",
    "未发生",
    "未见",
    "未发现",
    "未构成",
    "不涉及",
    "避免",
)
_NEGATION_TAILS = ("不", "未", "无", "没", "非")
_EVENT_NEGATION_PHRASES = (
    "终止",
    "取消",
    "放弃",
    "不再",
    "没有",
    "未能",
    "无法",
    "尚未",
    "并未",
    "未出现",
    "不存在",
    "否认",
)

_DEGREE_UP = ("大幅", "显著", "明显", "严重", "重大", "急剧", "强劲", "持续")
_DEGREE_DOWN = ("略", "小幅", "轻微", "有所", "微幅")

# type, polarity, confidence, patterns
_EVENT_RULES: tuple[tuple[str, str, float, tuple[str, ...]], ...] = (
    ("终止减持", "positive", 0.70, (r"(?:终止|取消|放弃|不再)减持",)),
    ("终止增持", "negative", 0.60, (r"(?:终止|取消|放弃|不再)增持",)),
    (
        "业绩预增",
        "positive",
        0.95,
        (r"业绩预增", r"净利润.{0,12}(?:同比)?增长", r"预增"),
    ),
    (
        "业绩预亏",
        "negative",
        0.95,
        (r"业绩预亏", r"净利润.{0,12}(?:同比)?下降", r"预亏"),
    ),
    ("股份回购", "positive", 0.85, (r"股份回购", r"回购股份", r"拟回购")),
    ("股东增持", "positive", 0.75, (r"增持",)),
    ("股东减持", "negative", 0.75, (r"减持",)),
    ("中标/签约", "positive", 0.80, (r"中标", r"签订.{0,12}合同", r"签署.{0,12}协议")),
    ("分红派息", "positive", 0.65, (r"分红", r"派息", r"现金红利")),
    ("监管处罚", "negative", 0.95, (r"立案", r"行政处罚", r"罚款", r"监管函", r"警示函")),
    ("诉讼仲裁", "negative", 0.60, (r"诉讼", r"仲裁")),
    ("退市风险", "negative", 0.95, (r"退市风险", r"风险警示")),
    ("下调/不及预期", "negative", 0.75, (r"下调", r"低于预期", r"不及预期")),
    ("管理层变动", "neutral", 0.35, (r"辞职", r"离任", r"换帅")),
)
_EVENT_PATTERNS = tuple(
    (label, polarity, confidence, tuple(re.compile(pattern) for pattern in patterns))
    for label, polarity, confidence, patterns in _EVENT_RULES
)


@dataclass(frozen=True)
class SentimentEvent:
    type: str
    polarity: str
    confidence: float
    evidence: str
    evidence_source: str
    matched: str


@dataclass(frozen=True)
class SentimentAnalysis:
    score: float
    label: str
    events: tuple[SentimentEvent, ...]
    method: str = METHOD


def _label(score: float) -> str:
    if score >= LABEL_THRESHOLD:
        return "bullish"
    if score <= -LABEL_THRESHOLD:
        return "bearish"
    return "neutral"


def _is_negated(prefix: str) -> bool:
    if prefix.rstrip().endswith(_NEGATION_TAILS):
        return True
    return any(phrase in prefix for phrase in _NEGATION_PHRASES)


def _is_event_negated(prefix: str) -> bool:
    if prefix.rstrip().endswith(_NEGATION_TAILS):
        return True
    return any(phrase in prefix for phrase in _EVENT_NEGATION_PHRASES)


def _lexical_score(text: str, scale: float) -> float:
    covered: list[tuple[int, int]] = []
    total = 0.0
    for term, weight in _LEXICON_SORTED:
        for match in re.finditer(re.escape(term), text):
            start, end = match.span()
            if any(start < right and end > left for left, right in covered):
                continue
            covered.append((start, end))
            prefix = text[max(0, start - 8) : start]
            value = weight * scale
            if _is_negated(prefix):
                value = -value
            if any(word in prefix for word in _DEGREE_UP):
                value *= 1.35
            elif any(word in prefix for word in _DEGREE_DOWN):
                value *= 0.65
            total += value
    return total


def _snippet(text: str, start: int, end: int, left: int = 30, right: int = 70) -> str:
    start = max(0, start - left)
    end = min(len(text), end + right)
    snippet = text[start:end].strip()
    if len(snippet) > MAX_EVIDENCE_CHARS:
        # 保留匹配附近的内容；只在原文字符串上裁剪，保证证据仍是原文子串。
        focus = min(max(end - start, 1), MAX_EVIDENCE_CHARS)
        snippet = snippet[:MAX_EVIDENCE_CHARS]
        del focus
    return snippet


def _find_event(
    text: str, patterns: Iterable[re.Pattern[str]]
) -> tuple[re.Match[str], str] | None:
    for pattern in patterns:
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 8) : match.start()]
            if _is_event_negated(prefix):
                continue
            return match, match.group(0)
    return None


def _extract_events(title: str, content: str) -> list[SentimentEvent]:
    events: list[SentimentEvent] = []
    for label, polarity, confidence, patterns in _EVENT_PATTERNS:
        title_match = _find_event(title, patterns)
        if title_match is not None:
            match, matched = title_match
            events.append(
                SentimentEvent(
                    type=label,
                    polarity=polarity,
                    confidence=confidence,
                    evidence=_snippet(title, match.start(), match.end()),
                    evidence_source="title",
                    matched=matched,
                )
            )
            continue
        content_match = _find_event(content, patterns)
        if content_match is None:
            continue
        match, matched = content_match
        events.append(
            SentimentEvent(
                type=label,
                polarity=polarity,
                confidence=confidence,
                evidence=_snippet(content, match.start(), match.end()),
                evidence_source="clean_content",
                matched=matched,
            )
        )
    return events


def analyze_text(title: str, content: str) -> dict[str, Any]:
    title = title or ""
    content = content or ""
    events = _extract_events(title, content)
    raw = _lexical_score(title, TITLE_WEIGHT) + _lexical_score(content, 1.0)
    for event in events:
        if event.polarity == "positive":
            raw += event.confidence * EVENT_BIAS
        elif event.polarity == "negative":
            raw -= event.confidence * EVENT_BIAS
    score = round(math.tanh(raw / 4.0), 6)
    return {
        "sentiment_score": score,
        "sentiment_label": _label(score),
        "sentiment_events": [asdict(event) for event in events],
        "sentiment_method": METHOD,
    }


def analyze_item(item: dict[str, Any]) -> dict[str, Any]:
    return analyze_text(item.get("title", ""), item.get("clean_content", ""))


def summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    """为当前可见报道给出轻量情绪指数；P4 会在此基础上增加时间窗与截止过滤。"""
    scores = [float(item.get("sentiment_score", 0.0)) for item in items]
    score = round(sum(scores) / len(scores), 6) if scores else 0.0
    labels = [item.get("sentiment_label", "neutral") for item in items]
    events = [event for item in items for event in item.get("sentiment_events", [])]
    return {
        "score": score,
        "label": _label(score),
        "sample_count": len(items),
        "bullish": labels.count("bullish"),
        "bearish": labels.count("bearish"),
        "neutral": labels.count("neutral"),
        "positive_events": sum(1 for event in events if event.get("polarity") == "positive"),
        "negative_events": sum(1 for event in events if event.get("polarity") == "negative"),
        "method": METHOD,
        "window": "all",
    }
