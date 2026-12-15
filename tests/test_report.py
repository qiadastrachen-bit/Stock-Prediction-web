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

if __name__ == "__main__":
    unittest.main()
