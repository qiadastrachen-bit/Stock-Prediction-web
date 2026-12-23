"""阶段四融合研判：文本量化、时间对齐、概率、辩论、事件关联与 ML 对照。"""

from __future__ import annotations

import os

os.environ["MARKET_PROVIDER"] = "mock"
os.environ["LLM_ENABLED"] = "0"

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.fusion.causal import build_causal_graph
from app.fusion.common import effective_trading_day, parse_time
from app.fusion.llm import validate_debate
from app.fusion.model import auc_score, fit_logistic, predict_probability
from app.fusion.service import build_fusion_report
from app.intel import db
from app.main import app
from app.market.service import MarketMeta, MarketResult, market_service
from app.market_data import Candle, HistorySeries
from app.report import _load_kit_status


def _candle(day: str, close: float, volume: int = 100) -> Candle:
    return Candle(day, close, close, close, close, volume)


def _weekdays(end: date, count: int) -> list[date]:
    days: list[date] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return list(reversed(days))


def _daily_points() -> list[Candle]:
    points = []
    for index, day in enumerate(_weekdays(date(2026, 12, 8), 132)):
        close = round(100 + index * 0.08 + (index % 9) * 0.25, 2)
        points.append(Candle(day.isoformat(), close, close, close, close, 100_000 + index * 100))
    return points


def _benchmark_points() -> list[Candle]:
    points = []
    for index, day in enumerate(_weekdays(date(2026, 12, 8), 132)):
        close = round(3800 + index * 0.4 + (index % 5) * 0.2, 2)
        points.append(Candle(day.isoformat(), close, close, close, close, 1_000_000))
    return points


def _half_hour_points() -> list[Candle]:
    points = []
    price = 100.0
    for day in _weekdays(date(2026, 12, 8), 8):
        for label in ("10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00"):
            price = round(price * 1.001, 2)
            points.append(
                Candle(f"{day.isoformat()} {label}", price, price, price, price, 5000)
            )
    return points


def _fake_history(symbol: str, range_key: str, period: str = "1d"):
    if symbol == "SH000300":
        points, name, kind = _benchmark_points(), "沪深300", "index"
    elif period == "30m":
        points, name, kind = _half_hour_points(), "新莱应材", "stock"
    else:
        points, name, kind = _daily_points(), "新莱应材", "stock"
    return MarketResult(
        data=HistorySeries(
            symbol,
            name,
            symbol[:2],
            kind,
            "CNY",
            range_key,
            tuple(points),
            period=period,
        ),
        meta=MarketMeta("mock", True),
    )


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(temp) / "intel.sqlite"))
        self.client = self.enterContext(TestClient(app))
        fetched = self.client.post("/api/intel/fetch", json={"query": "SH600519", "snapshot": True})
        self.assertEqual(fetched.status_code, 200, fetched.text)


class FusionApiTest(SnapshotCase):
    def fusion(self, **params):
        response = self.client.get("/api/v1/stocks/SH600519/fusion", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_endpoint_has_quantified_text_alignment_probability_and_explanations(self):
        data = self.fusion(window_hours=720)
        self.assertEqual(data["symbol"], "SH600519")
        self.assertTrue(data["decision_time"])
        self.assertEqual(data["alignment"]["news_before"], data["decision_time"])
        self.assertGreater(data["text_features"]["sample_count"], 0)
        self.assertTrue(-1 <= data["text_features"]["score"] <= 1)
        self.assertTrue(0 <= data["text_features"]["confidence"] <= 1)
        self.assertTrue(-1 <= data["market_features"]["score"] <= 1)
        self.assertLessEqual(data["market_features"]["as_of"], data["decision_time"][:10])
        self.assertGreater(data["market_features"]["bars_used"], 20)
        fusion = data["fusion"]
        self.assertTrue(0 <= fusion["probability_up"] <= 1)
        self.assertAlmostEqual(
            sum(item["contribution"] for item in fusion["contributions"]),
            fusion["score"],
            places=3,
        )
        self.assertAlmostEqual(sum(fusion["weights"].values()), 1.0, places=3)
        self.assertIn("formula", fusion)
        self.assertIn("权重为先验", fusion["note"])
        self.assertEqual(len(data["debate"]["bull"]["points"]) > 0, True)
        self.assertEqual(len(data["debate"]["bear"]["points"]) > 0, True)
        self.assertIn("verdict", data["debate"]["referee"])
        self.assertFalse(data["debate"]["llm_used"])
        self.assertIn("events", data["causal_graph"])
        self.assertIn("graph", data["causal_graph"])
        self.assertIn("usable", data["ml"])
        for item in data["alignment"]["included_news"]:
            self.assertLessEqual(item["time"], data["decision_time"])
        excluded_future = [
            row
            for row in data["alignment"]["excluded_news"]
            if "decision_time" in str(row.get("reason"))
        ]
        self.assertTrue(excluded_future)
        for heading in (
            "## 1. 一页结论",
            "## 2. 时间对齐与数据口径",
            "## 3. 场外文本量化提取",
            "## 5. 融合逻辑与涨跌概率",
            "## 6. 机器学习融合对照",
            "## 7. 多空辩论",
            "## 8. 事件—股价异动关联图谱",
            "## 9. 风险、局限与复核",
        ):
            self.assertIn(heading, data["markdown"])
        self.assertIn("不构成投资建议", data["markdown"])

    def test_historical_decision_time_removes_future_news_and_uses_text_weight_zero(self):
        data = self.fusion(window_hours=720, decision_time="2026-11-20 15:00")
        self.assertEqual(data["mode"], "historical")
        self.assertEqual(data["decision_time"], "2026-11-20 15:00")
        self.assertEqual(data["text_features"]["sample_count"], 0)
        self.assertEqual(data["text_features"]["label"], "no_sample")
        self.assertEqual(data["fusion"]["weights"]["text"], 0.0)
        self.assertEqual(data["alignment"]["included_count"], 0)
        self.assertLessEqual(data["market_features"]["as_of"], "2026-11-20")
        self.assertTrue(0 <= data["fusion"]["probability_up"] <= 1)
        self.assertIn("场外文本（加权情绪 × 置信度）", data["markdown"])
        self.assertIn("文本侧不参与加权", data["markdown"])

    def test_no_news_still_gives_a_probability_and_explicit_no_sample_label(self):
        data = self.fusion(window_hours=1)
        self.assertEqual(data["text_features"]["sample_count"], 0)
        self.assertEqual(data["fusion"]["weights"]["text"], 0.0)
        self.assertTrue(0 <= data["fusion"]["probability_up"] <= 1)
        self.assertEqual(data["fusion"]["label"], "新闻样本不足")
        self.assertIn("文本侧没有样本", data["markdown"])

    def test_invalid_period_and_window_are_rejected(self):
        response = self.client.get("/api/v1/stocks/SH600519/fusion?period=5m")
        self.assertEqual(response.status_code, 422)
        response = self.client.get("/api/v1/stocks/SH600519/fusion?window_hours=0")
        self.assertEqual(response.status_code, 422)

class FusionCausalTest(unittest.TestCase):
    def test_after_close_news_maps_to_next_trading_day_and_abnormal_return(self):
        dates = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
        stock = [_candle(day, close) for day, close in zip(dates, [10, 11, 9, 9.5, 9.8])]
        benchmark = [
            _candle(day, close) for day, close in zip(dates, [100, 101, 101, 102, 102.5])
        ]
        rows = [
            {
                "time": "2026-12-08 16:00",
                "title": "盘后发布利好公告",
                "url": "https://example.test/1",
                "included": True,
                "sentiment_label": "bullish",
                "sentiment_score": 0.6,
                "events": [{"type": "分红派息", "polarity": "positive"}],
            }
        ]
        graph = build_causal_graph(
            rows,
            stock,
            benchmark,
            parse_time("2026-12-11 15:00"),
        )
        self.assertEqual(len(graph["events"]), 1)
        event = graph["events"][0]
        self.assertEqual(event["effective_date"], "2026-12-09")
        self.assertAlmostEqual(event["stock_return_percent"], (9 / 11 - 1) * 100, places=2)
        self.assertAlmostEqual(event["benchmark_return_percent"], 0.0, places=2)
        self.assertAlmostEqual(event["abnormal_return_percent"], (9 / 11 - 1) * 100, places=2)
        self.assertEqual(event["association"], "反向异动")
        self.assertTrue(graph["summary"]["significant_count"] == 1)
        self.assertEqual(graph["graph"]["event_count"], 1)

    def test_effective_day_rules(self):
        dates = ["2026-12-07", "2026-12-08", "2026-12-09"]
        self.assertEqual(effective_trading_day(parse_time("2026-12-07 14:59"), dates), "2026-12-07")
        self.assertEqual(effective_trading_day(parse_time("2026-12-07 15:00"), dates), "2026-12-07")
        self.assertEqual(effective_trading_day(parse_time("2026-12-07 15:01"), dates), "2026-12-08")
        self.assertEqual(effective_trading_day(parse_time("2026-12-06 10:00"), dates), "2026-12-07")
        self.assertIsNone(effective_trading_day(parse_time("2026-11-20 10:00"), dates))
        self.assertIsNone(effective_trading_day(parse_time("2026-12-20 10:00"), dates))


class FusionModelAndDebateTest(SnapshotCase):
    def test_logistic_fit_is_deterministic_and_auc_handles_ties(self):
        rows = [[-2.0], [-1.0], [1.0], [2.0], [0.2], [0.4]]
        labels = [0, 0, 1, 1, 1, 0]
        first = fit_logistic(rows, labels, l2=0.5, iterations=150)
        second = fit_logistic(rows, labels, l2=0.5, iterations=150)
        self.assertEqual(first, second)
        self.assertAlmostEqual(
            predict_probability(first, [3.0]), predict_probability(second, [3.0]), places=12
        )
        self.assertAlmostEqual(auc_score([0.1, 0.5, 0.5, 0.9], [0, 0, 1, 1]), 0.875, places=6)
        self.assertIsNone(auc_score([0.1, 0.9], [1, 1]))

    def test_rule_debate_does_not_invent_evidence_when_no_sample(self):
        data = build_fusion_report(
            "SH600519",
            period="1d",
            range_key="3M",
            window_hours=1,
        )
        self.assertEqual(data["text_features"]["sample_count"], 0)
        debate = data["debate"]
        self.assertIn("文本侧没有样本", data["markdown"])
        claims = " ".join(point["claim"] for point in debate["bull"]["points"] + debate["bear"]["points"])
        self.assertIn("文本侧没有样本", claims)
        self.assertTrue(debate["referee"]["watch"])

    def test_llm_failure_falls_back_to_rule_debate(self):
        with (
            patch("app.fusion.service.llm_client.available", return_value=True),
            patch(
                "app.fusion.service.llm_client.generate_debate",
                side_effect=RuntimeError("boom"),
            ),
        ):
            data = build_fusion_report(
                "SH600519",
                period="1d",
                range_key="3M",
                window_hours=720,
            )
        self.assertTrue(data["llm"]["configured"])
        self.assertFalse(data["llm"]["used"])
        self.assertFalse(data["debate"]["llm_used"])
        self.assertEqual(data["debate"]["method"], "evidence-debate-v1")
        self.assertIn("LLM 调用失败", data["debate"]["llm_note"])
        self.assertIn("LLM 调用失败", data["markdown"])

    def test_llm_debate_is_used_when_configured_and_valid(self):
        payload = {
            "bull": {
                "role": "多头分析师",
                "stance": "证据支持",
                "points": [{"claim": "利好", "evidence": "分红公告"}],
            },
            "bear": {
                "role": "空头分析师",
                "stance": "证据有限",
                "points": [{"claim": "风险", "evidence": "盘面偏弱"}],
            },
            "referee": {
                "role": "裁判 / 风控",
                "verdict": "中性",
                "reason": "证据有限",
                "watch": ["关注量能"],
            },
        }
        with (
            patch("app.fusion.service.llm_client.available", return_value=True),
            patch(
                "app.fusion.service.llm_client.generate_debate",
                return_value=(payload, {"model": "test-model", "base_url": "https://example.test"}),
            ),
        ):
            data = build_fusion_report(
                "SH600519",
                period="1d",
                range_key="3M",
                window_hours=720,
            )
        self.assertTrue(data["llm"]["used"])
        self.assertTrue(data["debate"]["llm_used"])
        self.assertEqual(data["debate"]["method"], "llm-debate:test-model")
        self.assertEqual(data["debate"]["referee"]["verdict"], "中性")

    def test_validate_debate_rejects_incomplete_payload(self):
        with self.assertRaises(ValueError):
            validate_debate({"bull": {"points": []}})
        clean = validate_debate(
            {
                "bull": {"points": [{"claim": "a", "evidence": "b"}]},
                "bear": {"points": [{"claim": "c", "evidence": "d"}]},
                "referee": {"verdict": "e", "reason": "f", "watch": ["g"]},
            }
        )
        self.assertEqual(clean["bull"]["role"], "多头分析师")
        self.assertEqual(clean["referee"]["watch"], ["g"])


class FusionKitBranchTest(SnapshotCase):
    def test_kit_status_switch_uses_kit_score(self):
        kit = _load_kit_status("300260.SZ", "30m", "2026-12-08 15:00")
        self.assertTrue(kit["used_in_conclusion"])
        with patch.object(market_service, "history", side_effect=_fake_history):
            data = build_fusion_report(
                "SZ300260",
                period="30m",
                range_key="1M",
                window_hours=72,
                decision_time="2026-12-08 15:00",
            )
        self.assertTrue(data["fusion"]["kit_used"])
        self.assertGreater(data["fusion"]["weights"]["kit"], 0)
        self.assertIsNotNone(data["fusion"]["kit_score"])
        self.assertIn("概率结果", data["markdown"])
        self.assertIn("KiT 多路径", data["markdown"])


if __name__ == "__main__":
    unittest.main()
