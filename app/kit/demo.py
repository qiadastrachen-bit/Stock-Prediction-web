"""Validate and read the precomputed KiT baseline demo JSON.

This module intentionally uses only the standard library: the Web service reads
the already-computed result and never imports torch.
"""

from __future__ import annotations

import json
import math
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEMO_PATH = PROJECT_ROOT / "data" / "kit" / "demo.json"
OOS_DEMO_PATH = PROJECT_ROOT / "data" / "kit" / "demo_oos.json"

REQUIRED_FIELDS = (
    "schema_version",
    "symbol",
    "period",
    "decision_time",
    "anchor_close",
    "history_bars",
    "horizon_bars",
    "k_paths",
    "paths",
    "prediction_timestamps",
    "metrics",
    "model",
    "labels",
    "notice",
    "source",
    "is_mock",
    "is_precomputed",
    "is_realtime",
)

# These fields would expose the real future that KiT is asked to forecast.
# They must never reach the page.
FORBIDDEN_FUTURE_FIELDS = {
    "act_ohlcv",
    "act_ret",
    "act_percentile",
    "act_in_q05_q95",
    "actual_future",
    "future_actual",
    "curve_corr",
}


class KitDemoError(RuntimeError):
    """The precomputed KiT result is missing or malformed."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise KitDemoError(message)


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _contains_forbidden_field(value) -> str | None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in FORBIDDEN_FUTURE_FIELDS or str(key).startswith("act_"):
                return str(key)
            found = _contains_forbidden_field(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _contains_forbidden_field(item)
            if found:
                return found
    return None


def load_kit_demo(path: Path | None = None) -> dict:
    """Return the validated demo payload or raise :class:`KitDemoError`."""
    target = Path(path) if path is not None else DEMO_PATH
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise KitDemoError("KiT 固定案例结果尚未生成（data/kit/demo.json 不存在）。") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise KitDemoError("KiT 固定案例结果无法读取。") from exc

    _require(isinstance(payload, dict), "KiT 固定案例结果格式无效。")
    missing = [field for field in REQUIRED_FIELDS if field not in payload]
    _require(not missing, f"KiT 固定案例结果缺少字段：{', '.join(missing)}")
    _require(payload.get("source") == "kit", "KiT 固定案例来源不正确。")
    _require(payload.get("is_precomputed") is True, "KiT 固定案例必须标记为预计算。")
    _require(payload.get("is_realtime") is False, "KiT 固定案例不能被标记为实时。")
    _require(payload.get("is_mock") is False, "KiT 固定案例不能被标记为模拟行情。")

    k_paths = payload.get("k_paths")
    horizon = payload.get("horizon_bars")
    _require(_positive_int(k_paths), "KiT 路径数 k_paths 无效。")
    _require(_positive_int(horizon), "KiT 预测窗口 horizon_bars 无效。")

    paths = payload.get("paths")
    _require(isinstance(paths, list) and len(paths) == k_paths, "KiT 路径数量与 k_paths 不一致。")
    for index, path_values in enumerate(paths):
        _require(
            isinstance(path_values, list) and len(path_values) == horizon,
            f"KiT 第 {index + 1} 条路径长度与 horizon_bars 不一致。",
        )
        for value in path_values:
            _require(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value),
                "KiT 路径包含非有限数值。",
            )

    timestamps = payload.get("prediction_timestamps")
    _require(
        isinstance(timestamps, list) and len(timestamps) == horizon,
        "KiT 预测时间戳数量与 horizon_bars 不一致。",
    )
    _require(
        all(isinstance(ts, str) and ts > str(payload.get("decision_time")) for ts in timestamps),
        "KiT 预测时间戳必须晚于 decision_time。",
    )

    metrics = payload.get("metrics")
    _require(isinstance(metrics, dict), "KiT 指标对象缺失。")
    _require(metrics.get("path_count") == k_paths, "KiT 指标中的 path_count 与 k_paths 不一致。")
    for key in (
        "mean_return",
        "median_return",
        "up_path_share",
        "return_q05",
        "return_q95",
        "return_std",
        "within_path_volatility",
    ):
        value = metrics.get(key)
        _require(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value),
            f"KiT 指标 {key} 无效。",
        )

    forbidden = _contains_forbidden_field(payload)
    _require(
        forbidden is None,
        f"KiT 固定案例结果混入了未来真实结果字段：{forbidden}",
    )
    return payload
