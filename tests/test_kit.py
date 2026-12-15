"""Regression tests for the read-only KiT baseline demo."""

from __future__ import annotations

import os

os.environ["MARKET_PROVIDER"] = "mock"

import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.kit.demo import KitDemoError, load_kit_demo
from app.main import app


class KitDemoTest(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_endpoint_serves_fixed_precomputed_case(self):
        response = self.client.get("/api/v1/kit/demo")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["X-Data-Source"], "kit-precomputed")
        data = response.json()

        self.assertEqual(data["source"], "kit")
        self.assertFalse(data["is_mock"])
        self.assertTrue(data["is_precomputed"])
        self.assertFalse(data["is_realtime"])
        self.assertTrue(data["labels"]["fixed_case"])
        self.assertTrue(data["labels"]["precomputed"])
        self.assertFalse(data["labels"]["realtime"])
        self.assertFalse(data["labels"]["stage3_final"])
        self.assertEqual(data["symbol"], "300260.SZ")
        self.assertEqual(data["period"], "30m")
        self.assertEqual(data["decision_time"], "2026-01-26 15:00")
        self.assertEqual(data["k_paths"], 16)
        self.assertIn("step_market_284M_train260410", data["model"]["checkpoint"])
        self.assertTrue(data["model"]["in_sample"])
        self.assertIn("训练区间内", data["notice"])

        self.assertEqual(len(data["paths"]), 16)
        self.assertEqual(len(data["prediction_timestamps"]), data["horizon_bars"])
        self.assertEqual(data["metrics"]["path_count"], 16)
        for path in data["paths"]:
            self.assertEqual(len(path), data["horizon_bars"])
            self.assertTrue(all(math.isfinite(value) for value in path))

    def test_payload_does_not_expose_actual_future_results(self):
        data = self.client.get("/api/v1/kit/demo").json()
        forbidden = {
            "act_ohlcv",
            "act_ret",
            "act_percentile",
            "act_in_q05_q95",
            "actual_future",
            "future_actual",
            "curve_corr",
        }

        def walk(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    self.assertNotIn(key, forbidden)
                    self.assertFalse(key.startswith("act_"))
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(data)

    def test_endpoint_serves_sample_out_case(self):
        response = self.client.get("/api/v1/kit/demo", params={"case": "oos"})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["symbol"], "300260.SZ")
        self.assertEqual(data["decision_time"], "2026-12-08 15:00")
        self.assertFalse(data["model"]["in_sample"])
        self.assertEqual(data["data"]["repository"], "sina_public_api")
        self.assertIn("样本外", data["notice"])
        forbidden = {"act_ohlcv", "act_ret", "act_percentile", "act_in_q05_q95", "actual_future", "future_actual", "curve_corr"}

        def walk(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    self.assertNotIn(key, forbidden)
                    self.assertFalse(key.startswith("act_"))
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(data)

    def test_unknown_kit_case_is_rejected(self):
        response = self.client.get("/api/v1/kit/demo", params={"case": "missing"})
        self.assertEqual(response.status_code, 422)

    def test_loader_rejects_actual_future_field(self):
        payload = load_kit_demo()
        payload["act_ret"] = 0.1
        with TemporaryDirectory() as temp:
            path = Path(temp) / "bad.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(KitDemoError):
                load_kit_demo(path)

    def test_missing_demo_returns_503(self):
        with TemporaryDirectory() as temp:
            with patch("app.kit.demo.DEMO_PATH", Path(temp) / "missing.json"):
                response = self.client.get("/api/v1/kit/demo")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["source"], "kit")

    def test_index_contains_kit_panel(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="kit"', response.text)
        self.assertIn('id="kit-chart"', response.text)
        self.assertIn("固定案例 / 预计算 / 非实时 / 非阶段三最终版", response.text)


if __name__ == "__main__":
    unittest.main()
