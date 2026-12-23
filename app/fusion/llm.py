"""可选的 OpenAI 兼容 LLM 适配（多空辩论增强）。

默认不启用：只有显式配置 LLM_API_KEY/DEEPSEEK_API_KEY/OPENAI_API_KEY 时才会调用。
任何网络错误、超时、非 JSON 或字段缺失都会抛异常，由上层回退到规则辩论。
密钥只从环境变量读取，不写入响应、日志或报告。
"""

from __future__ import annotations

import json
import os
import re

import httpx

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
TIMEOUT_SECONDS = 30.0

SYSTEM_PROMPT = (
    "你是 A 股研究团队的辩论主持人。只能使用用户提供的证据和数字，不得编造事实、"
    "不得引用未提供的新闻，也不得给出买卖指令。请用简体中文输出严格 JSON："
    '{"bull":{"role":"多头分析师","stance":"...","points":[{"claim":"...","evidence":"..."}]},'
    '"bear":{"role":"空头分析师","stance":"...","points":[{"claim":"...","evidence":"..."}]},'
    '"referee":{"role":"裁判 / 风控","verdict":"...","reason":"...","watch":["..."]}}。'
    "每方 2-4 条论点，evidence 必须引用上下文中的数字或原文证据；"
    "若证据不足，直接说明证据不足，不要补全。"
)


def config() -> dict | None:
    if os.getenv("LLM_ENABLED", "1").strip().lower() in {"0", "false", "no", "off"}:
        return None
    key = (
        os.getenv("LLM_API_KEY")
        or os.getenv("DEEPSEEK_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )
    if not key:
        return None
    base_url = (os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    model = os.getenv("LLM_MODEL") or DEFAULT_MODEL
    return {"api_key": key, "base_url": base_url, "model": model}


def available() -> bool:
    return config() is not None


def _endpoint(base_url: str) -> str:
    if base_url.endswith("/chat/completions"):
        return base_url
    return base_url + "/chat/completions"


def _extract_json(content: str) -> dict:
    text = content.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("LLM 返回的不是 JSON 对象")
    return payload


def chat_json(system: str, user: str, timeout: float = TIMEOUT_SECONDS):
    settings = config()
    if settings is None:
        raise RuntimeError("LLM 未配置")
    body = {
        "model": settings["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings['api_key']}",
        "Content-Type": "application/json",
    }
    response = httpx.post(
        _endpoint(settings["base_url"]),
        headers=headers,
        json=body,
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    content = payload["choices"][0]["message"]["content"]
    return _extract_json(content), {"model": settings["model"], "base_url": settings["base_url"]}


def _text(value, limit: int = 500) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def validate_debate(payload: dict) -> dict:
    """只保留预期字段，避免把 LLM 任意输出直接暴露到页面/报告。"""
    result = {}
    for side in ("bull", "bear"):
        section = payload.get(side)
        if not isinstance(section, dict):
            raise ValueError(f"缺少 {side}")
        points = section.get("points")
        if not isinstance(points, list) or not points:
            raise ValueError(f"{side}.points 为空")
        clean_points = []
        for point in points[:4]:
            if not isinstance(point, dict):
                continue
            claim, evidence = _text(point.get("claim"), 240), _text(point.get("evidence"), 600)
            if claim and evidence:
                clean_points.append({"claim": claim, "evidence": evidence})
        if not clean_points:
            raise ValueError(f"{side}.points 无有效内容")
        result[side] = {
            "role": _text(section.get("role"), 40) or ("多头分析师" if side == "bull" else "空头分析师"),
            "stance": _text(section.get("stance"), 160),
            "points": clean_points,
        }
    referee = payload.get("referee")
    if not isinstance(referee, dict):
        raise ValueError("缺少 referee")
    watch = referee.get("watch")
    if not isinstance(watch, list):
        watch = []
    result["referee"] = {
        "role": _text(referee.get("role"), 40) or "裁判 / 风控",
        "verdict": _text(referee.get("verdict"), 400),
        "reason": _text(referee.get("reason"), 800),
        "watch": [_text(item, 200) for item in watch[:4] if _text(item, 200)],
    }
    if not result["referee"]["verdict"] or not result["referee"]["reason"]:
        raise ValueError("referee 内容不完整")
    return result


def generate_debate(context: dict) -> tuple[dict, dict]:
    """调用 LLM 生成并校验辩论；调用方负责失败回退。"""
    user = (
        "以下是系统已经计算好的证据与数字，请严格基于这些内容辩论：\n"
        + json.dumps(context, ensure_ascii=False, indent=1)
    )
    payload, meta = chat_json(SYSTEM_PROMPT, user)
    return validate_debate(payload), meta
