"""纯 Python 逻辑回归：ML 融合对照与滚动评估。

项目不引入 numpy/scikit-learn；这里用标准化后的批量梯度下降实现一个确定性模型，
用于比较“只用盘面”和“盘面 + 文本”的已知样本外表现，不把 ML 概率当作主结论。
"""

from __future__ import annotations

import math
from statistics import pstdev
from typing import Sequence

from app.fusion.common import sigmoid

ML_METHOD = "logistic-regression-pure-python-v1"
MARKET_FEATURES = (
    "ret1",
    "ret5",
    "ret20",
    "ma_gap_5_20",
    "macd_hist_pct",
    "rsi_centered",
    "volume_ratio_minus1",
    "volatility_20",
)
TEXT_FEATURES = ("text_score_5d", "text_news_5d", "text_event_balance_5d")
ALL_FEATURES = MARKET_FEATURES + TEXT_FEATURES


def _matrix(samples: Sequence[dict], names: Sequence[str]) -> list[list[float]]:
    return [
        [float(sample["features"].get(name) or 0.0) for name in names]
        for sample in samples
    ]


def fit_logistic(
    rows: Sequence[Sequence[float]],
    labels: Sequence[int],
    l2: float = 1.0,
    learning_rate: float = 0.2,
    iterations: int = 220,
) -> dict:
    """拟合带 L2 的逻辑回归，返回标准化参数与系数。"""
    count = len(rows)
    if count == 0 or count != len(labels):
        raise ValueError("训练样本为空或标签数量不一致")
    width = len(rows[0])
    means = [sum(row[column] for row in rows) / count for column in range(width)]
    stds = []
    for column in range(width):
        values = [row[column] for row in rows]
        deviation = pstdev(values) if count > 1 else 0.0
        stds.append(deviation if deviation > 1e-12 else 1.0)
    normalized = [
        [(row[column] - means[column]) / stds[column] for column in range(width)]
        for row in rows
    ]
    rate = (sum(labels) + 1.0) / (count + 2.0)
    rate = min(max(rate, 0.05), 0.95)
    intercept = math.log(rate / (1 - rate))
    coefficients = [0.0] * width
    for _ in range(iterations):
        grad_intercept = 0.0
        grad = [0.0] * width
        for row, label in zip(normalized, labels):
            z = intercept
            for column in range(width):
                z += coefficients[column] * row[column]
            error = sigmoid(z) - label
            grad_intercept += error
            for column in range(width):
                grad[column] += error * row[column]
        intercept -= learning_rate * grad_intercept / count
        for column in range(width):
            coefficients[column] -= learning_rate * (
                grad[column] / count + l2 * coefficients[column] / count
            )
    return {
        "means": means,
        "stds": stds,
        "coefficients": coefficients,
        "intercept": intercept,
    }


def predict_probability(model: dict, row: Sequence[float]) -> float:
    z = float(model["intercept"])
    for index, value in enumerate(row):
        z += float(model["coefficients"][index]) * (
            (float(value) - float(model["means"][index])) / float(model["stds"][index])
        )
    return sigmoid(z)


def auc_score(probabilities: Sequence[float], labels: Sequence[int]) -> float | None:
    pairs = sorted(zip(probabilities, labels), key=lambda pair: pair[0])
    positives = sum(1 for _, label in pairs if label)
    negatives = len(pairs) - positives
    if positives == 0 or negatives == 0:
        return None
    rank_sum = 0.0
    index = 0
    while index < len(pairs):
        end = index
        while end < len(pairs) and pairs[end][0] == pairs[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        for position in range(index, end):
            if pairs[position][1]:
                rank_sum += average_rank
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def _metrics(probabilities: Sequence[float], labels: Sequence[int]) -> dict:
    if not probabilities:
        return {"samples": 0, "accuracy": None, "auc": None, "brier": None}
    predictions = [1 if value >= 0.5 else 0 for value in probabilities]
    accuracy = sum(1 for prediction, label in zip(predictions, labels) if prediction == label) / len(
        labels
    )
    brier = sum((value - label) ** 2 for value, label in zip(probabilities, labels)) / len(labels)
    auc = auc_score(probabilities, labels)
    return {
        "samples": len(labels),
        "accuracy": round(accuracy, 4),
        "auc": round(auc, 4) if auc is not None else None,
        "brier": round(brier, 4),
        "predicted_up_rate": round(sum(predictions) / len(predictions), 4),
    }


def walk_forward(
    rows: Sequence[Sequence[float]],
    labels: Sequence[int],
    min_train: int = 40,
    step: int = 5,
    iterations: int = 220,
) -> dict:
    """扩展窗口滚动：每次只用此前样本训练，预测随后 step 个交易日。"""
    probabilities: list[float] = []
    truths: list[int] = []
    if len(labels) < min_train + 1:
        return _metrics([], [])
    for start in range(min_train, len(labels), step):
        model = fit_logistic(rows[:start], labels[:start], iterations=iterations)
        for index in range(start, min(start + step, len(labels))):
            probabilities.append(predict_probability(model, rows[index]))
            truths.append(labels[index])
    return _metrics(probabilities, truths)


def run_ml_fusion(
    samples: Sequence[dict],
    min_train: int = 40,
    step: int = 5,
    iterations: int = 220,
) -> dict:
    """训练“盘面-only”与“盘面+文本”两个对照模型，并给出决策日概率。"""
    if not samples:
        return {
            "available": False,
            "usable": False,
            "reason": "没有可用的日线样本。",
            "method": ML_METHOD,
        }
    last = samples[-1]
    labeled = [sample for sample in samples if sample.get("label") is not None]
    if len(labeled) < min_train + 5:
        return {
            "available": False,
            "usable": False,
            "method": ML_METHOD,
            "reason": f"可用于训练/滚动评估的已知标签样本仅 {len(labeled)} 条，少于 {min_train + 5} 条。",
            "training": {
                "samples": len(labeled),
                "start": labeled[0]["date"] if labeled else None,
                "end": labeled[-1]["date"] if labeled else None,
            },
        }

    labels = [1 if sample["label"] else 0 for sample in labeled]
    market_rows = _matrix(labeled, MARKET_FEATURES)
    all_rows = _matrix(labeled, ALL_FEATURES)
    market_metrics = walk_forward(market_rows, labels, min_train, step, iterations)
    all_metrics = walk_forward(all_rows, labels, min_train, step, iterations)
    market_model = fit_logistic(market_rows, labels, iterations=iterations)
    all_model = fit_logistic(all_rows, labels, iterations=iterations)
    last_market = _matrix([last], MARKET_FEATURES)[0]
    last_all = _matrix([last], ALL_FEATURES)[0]

    covered = sum(1 for sample in labeled if float(sample["features"].get("text_news_5d") or 0) > 0)
    coverage = covered / len(labeled) if labeled else 0.0
    auc = all_metrics.get("auc")
    accuracy = all_metrics.get("accuracy")
    majority = max(sum(labels), len(labels) - sum(labels)) / len(labels)
    usable = bool(
        auc is not None
        and auc >= 0.55
        and accuracy is not None
        and accuracy >= majority
    )
    note = (
        "滚动评估使用扩展窗口（只用当日之前样本训练），指标只代表这只股票在当前可见历史内的表现；"
        "样本量小、新闻稀疏，不能当作泛化准确率或投资依据。"
    )
    if coverage < 0.2:
        note += f" 文本特征只在 {covered}/{len(labeled)} 个交易日有覆盖，ML 对文本的利用非常有限。"
    if not usable:
        note += " 滚动 AUC/准确率未超过“随机/多数类”基线，本模型不参与方向结论，仅作方法链路对照。"

    return {
        "available": True,
        "method": ML_METHOD,
        "feature_columns": {"market": list(MARKET_FEATURES), "text": list(TEXT_FEATURES)},
        "training": {
            "samples": len(labeled),
            "start": labeled[0]["date"],
            "end": labeled[-1]["date"],
            "prediction_date": last["date"],
            "min_train": min_train,
            "step": step,
        },
        "walk_forward": {
            "market_only": market_metrics,
            "text_market": all_metrics,
            "baseline_up_rate": round(sum(labels) / len(labels), 4),
            "majority_accuracy": round(max(sum(labels), len(labels) - sum(labels)) / len(labels), 4),
        },
        "prediction": {
            "date": last["date"],
            "market_only_probability_up": round(predict_probability(market_model, last_market), 4),
            "text_market_probability_up": round(predict_probability(all_model, last_all), 4),
        },
        "coefficients": {
            "market_only": [
                {"feature": name, "coefficient": round(value, 4)}
                for name, value in zip(MARKET_FEATURES, market_model["coefficients"])
            ],
            "text_market": [
                {"feature": name, "coefficient": round(value, 4)}
                for name, value in zip(ALL_FEATURES, all_model["coefficients"])
            ],
        },
        "text_coverage": round(coverage, 4),
        "usable": usable,
        "usable_rule": "滚动 AUC ≥ 0.55 且准确率不低于多数类基线才视为可用于方向对照",
        "note": note,
    }
