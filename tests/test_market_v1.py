"""V1 真实行情解析、缓存回退与服务/API 测试。"""

from __future__ import annotations

import os

os.environ["MARKET_PROVIDER"] = "mock"

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.market.cache import MarketCache
from app.market.service import MarketService
from app.market.sina import MarketProviderError, SinaMarketAdapter
from app.market_data import MockMarketAdapter, UnknownSymbolError, normalize_symbol

FIXTURES = Path(__file__).parent / "fixtures"


class SymbolTest(unittest.TestCase):
    def test_normalize_variants(self):
        self.assertEqual(normalize_symbol("600519"), "SH600519")
        self.assertEqual(normalize_symbol("600519.sh"), "SH600519")
        self.assertEqual(normalize_symbol("sz000001"), "SZ000001")
        self.assertEqual(normalize_symbol("000001.SZ"), "SZ000001")
        with self.assertRaises(UnknownSymbolError):
            normalize_symbol("ABC")


class SinaParseTest(unittest.TestCase):
    def setUp(self):
        self.adapter = SinaMarketAdapter()

    def read(self, name):
        return (FIXTURES / name).read_text(encoding="utf-8")

    def test_quote_fixture(self):
        quote = self.adapter.parse_quote("SH600519", self.read("sina_quote_SH600519.txt"))
        self.assertEqual(quote.name, "贵州茅台")
        self.assertEqual(quote.price, 1525.0)
        self.assertEqual(quote.prev_close, 1539.8)
        self.assertEqual(quote.volume, 3688737)
        self.assertEqual(quote.session_date, "2026-12-15")
        self.assertTrue(quote.updated_at.endswith("+08:00"))
        self.assertEqual(quote.kind, "stock")

    def test_search_fixture(self):
        results = self.adapter.parse_search(self.read("sina_search_000001.txt"))
        self.assertEqual([item.symbol for item in results], ["SH000001", "SZ000001"])
        self.assertEqual([item.kind for item in results], ["index", "stock"])

    def test_daily_and_minute_fixtures(self):
        daily = self.adapter.parse_history(
            "SH600519", "1d", "3M", self.read("sina_daily_SH600519.json")
        )
        self.assertEqual(len(daily.points), 100)
        self.assertEqual(daily.period, "1d")
        self.assertEqual(daily.points[-1].time, "2026-12-15")
        self.assertEqual(daily.points[-1].close, 1525.0)
        minute = self.adapter.parse_history(
            "SH600519", "30m", "3M", self.read("sina_30m_SH600519.json")
        )
        self.assertEqual(len(minute.points), 80)
        self.assertEqual(minute.period, "30m")
        self.assertEqual(minute.points[-1].time, "2026-12-15 15:00")


class FakePrimary:
    source = "sina"

    def __init__(self):
        self.calls = 0
        self.fail = False
        self.mock = MockMarketAdapter()

    def quote(self, symbol):
        self.calls += 1
        if self.fail:
            raise MarketProviderError("simulated outage")
        return self.mock.quote(symbol)

    def history(self, symbol, range_key, period="1d"):
        if self.fail:
            raise MarketProviderError("simulated outage")
        return self.mock.history(symbol, range_key, period)

    def search(self, query):
        if self.fail:
            raise MarketProviderError("simulated outage")
        return self.mock.search(query)


class MarketServiceTest(unittest.TestCase):
    def make_service(self, primary):
        temp = self.enterContext(TemporaryDirectory())
        cache = MarketCache(Path(temp) / "market.sqlite")
        return MarketService(primary=primary, cache=cache)

    def test_real_quote_and_cache_hit(self):
        primary = FakePrimary()
        service = self.make_service(primary)
        first = service.quote("SH600519")
        second = service.quote("SH600519")
        self.assertEqual(first.meta.source, "sina")
        self.assertFalse(first.meta.is_mock)
        self.assertEqual(primary.calls, 1)
        self.assertTrue(second.meta.cached)
        self.assertFalse(second.meta.is_mock)

    def test_provider_failure_falls_back_to_mock(self):
        primary = FakePrimary()
        primary.fail = True
        result = self.make_service(primary).quote("SH600519")
        self.assertEqual(result.meta.source, "mock")
        self.assertTrue(result.meta.is_mock)

    def test_stale_cache_is_used_when_provider_fails(self):
        primary = FakePrimary()
        service = self.make_service(primary)
        first = service.quote("SH600519")
        hit = service.cache.get("quote:sina:SH600519")
        self.assertIsNotNone(hit)
        service.cache.put("quote:sina:SH600519", hit.payload, hit.fetched_at - 60)
        primary.fail = True
        second = service.quote("SH600519")
        self.assertEqual(second.meta.source, "sina")
        self.assertEqual(first.data.symbol, second.data.symbol)
        self.assertTrue(second.meta.cached)
        self.assertTrue(second.meta.stale)

    def test_history_30m_mock_fallback(self):
        primary = FakePrimary()
        primary.fail = True
        result = self.make_service(primary).history("SH600519", "1M", "30m")
        self.assertEqual(result.data.period, "30m")
        self.assertEqual(result.meta.source, "mock")
        self.assertTrue(result.meta.is_mock)


class MarketApiTest(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_health_and_mock_source(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_mock"])
        self.assertEqual(response.headers["X-Data-Source"], "mock")

    def test_history_and_indicators_for_daily(self):
        history = self.client.get("/api/v1/stocks/SH600519/history?range=3M&period=1d")
        self.assertEqual(history.status_code, 200, history.text)
        data = history.json()
        self.assertEqual(data["period"], "1d")
        self.assertEqual(len(data["points"]), 66)
        self.assertEqual(data["as_of"], data["points"][-1]["time"])
        self.assertTrue(data["is_mock"])
        indicators = self.client.get("/api/v1/stocks/SH600519/indicators?range=3M&period=1d")
        self.assertEqual(indicators.status_code, 200, indicators.text)
        body = indicators.json()
        self.assertEqual(len(body["series"]), 66)
        self.assertIsNotNone(body["series"][4]["ma5"])
        self.assertIsNotNone(body["series"][59]["ma60"])
        self.assertEqual(indicators.headers["X-Data-Source"], "mock")

    def test_minute_history_and_validation(self):
        history = self.client.get("/api/v1/stocks/SH600519/history?range=1M&period=30m")
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["period"], "30m")
        self.assertEqual(len(history.json()["points"]), 176)
        self.assertIn(" ", history.json()["points"][-1]["time"])
        bad_period = self.client.get("/api/v1/stocks/SH600519/history?period=5m")
        self.assertEqual(bad_period.status_code, 422)
        bad_range = self.client.get("/api/v1/stocks/SH600519/history?period=30m&range=10Y")
        self.assertEqual(bad_range.status_code, 422)

    def test_short_daily_range_uses_longer_indicator_context(self):
        history = self.client.get("/api/v1/stocks/SH600519/history?range=1M&period=1d")
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(len(history.json()["points"]), 22)
        indicators = self.client.get(
            "/api/v1/stocks/SH600519/indicators?range=1M&period=1d"
        )
        self.assertEqual(indicators.status_code, 200, indicators.text)
        body = indicators.json()
        self.assertEqual(body["range"], "1M")
        self.assertEqual(len(body["series"]), 22)
        self.assertIsNotNone(body["series"][-1]["ma60"])
        self.assertIsNotNone(body["series"][-1]["macd_hist"])
        self.assertEqual(body["series"][-1]["time"], history.json()["points"][-1]["time"])


if __name__ == "__main__":
    unittest.main()
