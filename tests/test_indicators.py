"""V1 后端指标计算的确定性测试。"""

from __future__ import annotations

import unittest

from app.indicators import bollinger, compute_indicators, ema, macd, rsi, sma
from app.market_data import Candle


class IndicatorMathTest(unittest.TestCase):
    def test_sma_and_ema_leading_values(self):
        values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        self.assertEqual(sma(values, 3), [None, None, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(sma([1.0, 2.0], 3), [None, None])
        self.assertEqual(ema([1.0, 2.0, 3.0, 4.0, 5.0], 3), [None, None, 2.0, 3.0, 4.0])

    def test_macd_warmup(self):
        closes = [100.0] * 60
        dif, dea, hist = macd(closes)
        self.assertIsNone(dif[24])
        self.assertAlmostEqual(dif[25], 0.0)
        self.assertIsNone(dea[32])
        self.assertAlmostEqual(dea[33], 0.0)
        self.assertAlmostEqual(hist[33], 0.0)

    def test_rsi_known_values(self):
        closes = list(range(100, 115)) + [113]
        values = rsi(closes)
        self.assertIsNone(values[13])
        self.assertAlmostEqual(values[14], 100.0)
        self.assertAlmostEqual(values[15], 100.0 - 100.0 / (1.0 + 13.0), places=8)

    def test_bollinger_constant_series(self):
        closes = [10.0] * 20
        middle, upper, lower = bollinger(closes)
        self.assertIsNone(middle[18])
        self.assertAlmostEqual(middle[19], 10.0)
        self.assertAlmostEqual(upper[19], 10.0)
        self.assertAlmostEqual(lower[19], 10.0)

    def test_compute_indicators_aligns_rows(self):
        points = [
            Candle(f"2026-01-{index + 1:02d}", 10.0 + index, 11.0 + index, 9.0 + index, 10.5 + index, 1000 + index)
            for index in range(80)
        ]
        rows = compute_indicators(points)
        self.assertEqual(len(rows), 80)
        self.assertEqual(rows[0]["time"], points[0].time)
        self.assertIsNone(rows[3]["ma5"])
        self.assertIsNotNone(rows[4]["ma5"])
        self.assertIsNone(rows[58]["ma60"])
        self.assertIsNotNone(rows[59]["ma60"])
        self.assertEqual(
            {"macd_dif", "macd_dea", "macd_hist", "rsi14", "boll_mid", "boll_upper", "boll_lower"},
            set(rows[-1]) & {"macd_dif", "macd_dea", "macd_hist", "rsi14", "boll_mid", "boll_upper", "boll_lower"},
        )


if __name__ == "__main__":
    unittest.main()
