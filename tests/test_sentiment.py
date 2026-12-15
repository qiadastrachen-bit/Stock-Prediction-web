"""P2 规则情绪、事件与证据的确定性测试。"""

from __future__ import annotations

import unittest

from app.intel.sentiment import analyze_text, summarize


class SentimentRuleTest(unittest.TestCase):
    def test_positive_events_and_label(self):
        result = analyze_text(
            "公司发布业绩预增与股份回购公告",
            "公司预计净利润同比增长，并拟回购股份。",
        )
        self.assertGreater(result["sentiment_score"], 0.15)
        self.assertEqual(result["sentiment_label"], "bullish")
        event_types = {event["type"] for event in result["sentiment_events"]}
        self.assertIn("业绩预增", event_types)
        self.assertIn("股份回购", event_types)

    def test_negative_events_and_label(self):
        result = analyze_text(
            "公司被立案调查，股东拟减持",
            "公司收到行政处罚，股东计划减持股份。",
        )
        self.assertLess(result["sentiment_score"], -0.15)
        self.assertEqual(result["sentiment_label"], "bearish")
        event_types = {event["type"] for event in result["sentiment_events"]}
        self.assertIn("监管处罚", event_types)
        self.assertIn("股东减持", event_types)

    def test_positive_and_negative_events_can_coexist(self):
        result = analyze_text(
            "业绩预增但股东拟减持",
            "公司净利润同比增长，但股东计划减持股份。",
        )
        polarities = {event["polarity"] for event in result["sentiment_events"]}
        self.assertEqual(polarities, {"positive", "negative"})

    def test_negotiated_loss_is_not_bearish(self):
        result = analyze_text("公司回应", "公司未出现亏损，经营稳定。")
        self.assertNotEqual(result["sentiment_label"], "bearish")
        self.assertGreater(result["sentiment_score"], -0.15)

    def test_terminated_reduction_is_positive_not_negative_event(self):
        result = analyze_text("公司股东终止减持计划", "公司收到股东终止减持的通知。")
        event = next(e for e in result["sentiment_events"] if e["type"] == "终止减持")
        self.assertEqual(event["polarity"], "positive")
        self.assertNotIn("股东减持", {e["type"] for e in result["sentiment_events"]})

    def test_evidence_is_exact_substring(self):
        title = "贵州茅台公布现金分红计划"
        content = "贵州茅台发布利润分配方案，拟向全体股东派发现金红利，方案待股东大会审议。"
        result = analyze_text(title, content)
        self.assertTrue(result["sentiment_events"])
        for event in result["sentiment_events"]:
            source = title if event["evidence_source"] == "title" else content
            self.assertIn(event["evidence"], source)

    def test_summary_counts_and_method(self):
        items = [
            analyze_text("业绩预增", "净利润同比增长。") | {"id": 1},
            analyze_text("完成日常经营", "公司召开年度股东大会。") | {"id": 2},
        ]
        summary = summarize(items)
        self.assertEqual(summary["sample_count"], 2)
        self.assertEqual(summary["method"], "rule-lexicon-event-v1")
        self.assertIn(summary["label"], {"bullish", "neutral", "bearish"})


if __name__ == "__main__":
    unittest.main()
