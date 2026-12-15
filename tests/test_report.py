"""P4 自动报告：结构、指标上下文、时间窗口与 KiT 限制声明。"""

from __future__ import annotations

import os

os.environ["MARKET_PROVIDER"] = "mock"

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.intel import db
from app.main import app
from app.market.service import MarketMeta, MarketResult, market_service
from app.market_data import Candle, HistorySeries
from app.report import _fusion, _load_kit_status, build_report


class ReportTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(temp) / "intel.sqlite"))
        self.client = self.enterContext(TestClient(app))
        fetched = self.client.post("/api/intel/fetch", json={"query": "SH600519", "snapshot": True})
        self.assertEqual(fetched.status_code, 200, fetched.text)

    def report(self, **params):
        response = self.client.get("/api/v1/stocks/SH600519/report", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_report_has_sections_alignment_and_no_future_news(self):
        data = self.report(window_hours=720)
        self.assertEqual(data["symbol"], "SH600519")
        self.assertTrue(data["decision_time"])
        self.assertEqual(data["alignment"]["news_before"], data["decision_time"])
        self.assertGreater(data["news"]["sample_count"], 0)
        self.assertGreater(len(data["news"]["items"]), 0)
        for item in data["news"]["items"]:
            self.assertLessEqual(item["published_at"], data["decision_time"])
        self.assertGreater(data["technical"]["bars_used"], 0)
        self.assertFalse(data["kit"]["used_in_conclusion"])
        self.assertFalse(data["kit"]["available"])
        self.assertEqual(data["kit"]["reference_case"]["symbol"], "300260.SZ")
        self.assertTrue(data["kit"]["reference_case"]["in_sample"])
        self.assertFalse(data["fusion"]["used_kits"])
        for heading in ("## 1.", "## 2.", "## 3.", "## 4. KiT 多路径", "## 5.", "## 6.", "## 7."):
            self.assertIn(heading, data["markdown"])
        self.assertIn("不构成投资建议", data["markdown"])

    def test_short_daily_range_report_computes_ma60_and_macd(self):
        data = self.report(range="1M", window_hours=720)
        self.assertEqual(data["range"], "1M")
        self.assertIsNotNone(data["technical"]["ma60"])
        self.assertIsNotNone(data["technical"]["macd_hist"])

    def test_one_hour_window_has_no_snapshot_news(self):
        data = self.report(window_hours=1)
        self.assertEqual(data["news"]["sample_count"], 0)
        self.assertEqual(data["fusion"]["label"], "新闻样本不足")
        self.assertIn("窗口内没有入库新闻", data["markdown"])

    def test_invalid_period_is_rejected(self):
        response = self.client.get("/api/v1/stocks/SH600519/report?period=5m")
        self.assertEqual(response.status_code, 422)


class ReportKitAlignmentTest(unittest.TestCase):
    def test_oos_case_matches_only_its_own_decision_time(self):
        matched = _load_kit_status("SZ300260", "30m", "2026-12-08 15:00")
        self.assertTrue(matched["available"])
        self.assertTrue(matched["used_in_conclusion"])
        self.assertFalse(matched["case"]["in_sample"])
        self.assertEqual(matched["case"]["decision_time"], "2026-12-08 15:00")
        unmatched = _load_kit_status("SH600519", "30m", "2026-12-15 15:00")
        self.assertFalse(unmatched["used_in_conclusion"])
        self.assertIn("未参与", unmatched["reason"])

    def test_fusion_uses_kit_branch_when_aligned(self):
        kit = _load_kit_status("300260.SZ", "30m", "2026-12-08 15:00")
        sentiment = {"sample_count": 3, "label": "bullish", "score": 0.2}
        fusion = _fusion("偏强", 0.5, sentiment, kit)
        self.assertTrue(fusion["used_kits"])
        self.assertEqual(fusion["kit_bias"], "偏多")
        self.assertIn("同向偏多", fusion["label"])
        neutral = _fusion("偏强", 0.5, {"sample_count": 3, "label": "neutral", "score": 0.0}, kit)
        self.assertEqual(neutral["label"], "新闻中性、KiT偏多")

    def test_distinct_technical_fusion_scenarios(self):
        bullish_weak = _fusion(
            "偏弱", -0.5, {"sample_count": 3, "label": "bullish", "score": 0.3}
        )
        self.assertEqual(bullish_weak["label"], "利好但盘面偏弱")
        self.assertIn("技术面偏弱", bullish_weak["scenario"])
        bearish_strong = _fusion(
            "偏强", 0.5, {"sample_count": 1, "label": "bearish", "score": -0.2}
        )
        self.assertEqual(bearish_strong["label"], "利空但盘面偏强")
        self.assertIn("技术面偏强", bearish_strong["scenario"])
        self.assertNotEqual(bullish_weak["label"], bearish_strong["label"])


class ReportHistoricalAlignmentTest(unittest.TestCase):
    def test_historical_report_uses_only_bars_and_news_before_decision_time(self):
        points = (
            Candle("2026-12-07 14:30", 10, 10, 10, 10, 100),
            Candle("2026-12-07 15:00", 10, 11, 10, 11, 100),
            Candle("2026-12-08 14:30", 11, 12, 11, 12, 100),
            Candle("2026-12-08 15:00", 12, 13, 12, 13, 100),
            Candle("2026-12-09 10:00", 99, 99, 99, 99, 100),
            Candle("2026-12-15 15:00", 199, 199, 199, 199, 100),
        )
        history = MarketResult(
            data=HistorySeries(
                "SZ300260", "测试标的", "SZ", "stock", "CNY", "6M", points, period="30m"
            ),
            meta=MarketMeta("mock", True),
        )
        news = {
            "items": [
                {
                    "id": 1,
                    "title": "公司发布分红方案",
                    "source_label": "新闻",
                    "published_at": "2026-12-08 10:00",
                    "sentiment_score": 0.4,
                    "sentiment_label": "bullish",
                    "sentiment_events": [],
                }
            ],
            "sentiment_index": {
                "sample_count": 1,
                "label": "bullish",
                "score": 0.4,
                "bullish": 1,
                "bearish": 0,
                "neutral": 0,
                "positive_events": 0,
                "negative_events": 0,
                "method": "test",
            },
        }
        with (
            patch.object(
                market_service,
                "quote",
                side_effect=AssertionError("historical report must not read the current quote"),
            ),
            patch.object(market_service, "history", return_value=history),
            patch("app.report.read_intel", return_value=news) as read_mock,
        ):
            report = build_report(
                "SZ300260",
                period="30m",
                range_key="1M",
                window_hours=72,
                decision_time="2026-12-08 15:00",
            )
        self.assertEqual(report["mode"], "historical")
        self.assertEqual(report["decision_time"], "2026-12-08 15:00")
        self.assertEqual(report["market"]["price"], 13)
        self.assertEqual(report["technical"]["as_of"], "2026-12-08 15:00")
        self.assertLess(report["market"]["price"], 99)
        self.assertTrue(report["kit"]["used_in_conclusion"])
        self.assertFalse(report["kit"]["case"]["in_sample"])
        self.assertTrue(report["fusion"]["used_kits"])
        read_mock.assert_called_once()
        self.assertEqual(read_mock.call_args.kwargs["before"], "2026-12-08 15:00")
        self.assertEqual(read_mock.call_args.kwargs["since"], "2026-12-05 15:00")
        self.assertIn("样本外历史案例", report["kit"]["case"]["notice"])
        self.assertIn("KiT", report["markdown"])


if __name__ == "__main__":
    unittest.main()
