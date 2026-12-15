"""对齐接口测试：同一 decision_time 下新闻、情绪、KiT 与纳入/剔除标记。"""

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


class AlignmentApiTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(temp) / "intel.sqlite"))
        self.client = self.enterContext(TestClient(app))
        fetched = self.client.post("/api/intel/fetch", json={"query": "SH600519", "snapshot": True})
        self.assertEqual(fetched.status_code, 200, fetched.text)

    def test_alignment_exposes_inclusion_and_exclusion_reasons(self):
        response = self.client.get(
            "/api/v1/stocks/SH600519/alignment", params={"period": "1d", "window_hours": 720}
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["symbol"], "SH600519")
        self.assertTrue(data["decision_time"])
        self.assertEqual(data["as_of"]["news"], data["decision_time"])
        self.assertEqual(data["counts"]["all"], len(data["rows"]))
        self.assertEqual(data["counts"]["included"] + data["counts"]["excluded"], len(data["rows"]))
        self.assertGreater(data["counts"]["included"], 0)
        self.assertGreater(data["counts"]["excluded"], 0)
        future_rows = [row for row in data["rows"] if not row["included"] and "decision_time" in row["reason"]]
        self.assertTrue(future_rows)
        for row in data["rows"]:
            self.assertIn("time", row)
            self.assertIn("title", row)
            self.assertIn("events", row)
            self.assertIn("included", row)
            self.assertIn("reason", row)
            self.assertIn("daily_return_percent", row)
        self.assertTrue(data["sentiment_series"])
        self.assertTrue(data["market_series"])
        self.assertEqual(
            [point["date"] for point in data["market_series"]],
            sorted(point["date"] for point in data["market_series"]),
        )
        self.assertLessEqual(data["market_series"][-1]["date"], data["decision_time"][:10])
        for point in data["market_series"]:
            self.assertIn("close", point)
            self.assertIn("change_percent", point)
            self.assertIn("events", point)
            for event in point["events"]:
                self.assertEqual(event["time"][:10], point["date"])
                self.assertLessEqual(event["time"], data["decision_time"])
        self.assertIn("technical", data)
        self.assertIn("kit", data)
        self.assertEqual(data["sources"]["market"], "mock")

    def test_alignment_rejects_unknown_period(self):
        response = self.client.get("/api/v1/stocks/SH600519/alignment?period=5m")
        self.assertEqual(response.status_code, 422)

    def test_market_series_is_cut_at_historical_decision_time(self):
        response = self.client.get(
            "/api/v1/stocks/SH600519/alignment",
            params={"period": "1d", "window_hours": 720, "decision_time": "2026-11-20 15:00"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["market_series"])
        self.assertLessEqual(data["market_series"][-1]["date"], "2026-11-20")
        for point in data["market_series"]:
            for event in point["events"]:
                self.assertLessEqual(event["time"], "2026-11-20 15:00")


if __name__ == "__main__":
    unittest.main()
