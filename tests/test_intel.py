"""以真实快照和人工构造的边界案例复核场外信息。"""

import os

os.environ["MARKET_PROVIDER"] = "mock"

from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.intel import db
from app.intel.adapter import EastMoneyNewsAdapter, RawIntelItem, SAMPLE_PATH
from app.intel.cleaner import CHINA_TZ, make_hash
from app.intel.cninfo import CninfoAnnAdapter
from app.main import app

SUBJECT = "600519"
EVENT_BODY = (
    "贵州茅台旗下的进出口公司完成管理层调整，新任董事长已经到岗。"
    "此次调整由董事会审议通过，公司的进出口业务和对外销售渠道继续照常经营。"
)


def article(title, body, suffix, hours=0, source="eastmoney_news"):
    when = datetime(2026, 12, 6, 8) + timedelta(hours=hours)
    return RawIntelItem(SUBJECT, source, title, body, f"https://news.example/{suffix}", when.isoformat(" ", "minutes"))


class IntelTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(temp) / "intel.sqlite"))
        self.client = self.enterContext(TestClient(app))

    def fetch(self, query=SUBJECT, **options):
        return self.client.post("/api/intel/fetch", json={"query": query, **options})

    def read(self, query=SUBJECT, **options):
        response = self.client.get("/api/intel", params={"query": query, **options})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_snapshot_relevance_scope_and_exact_raw_content(self):
        first = self.fetch("SH600519", snapshot=True).json()
        second = self.fetch("600519.SH", snapshot=True).json()
        self.assertEqual((first["fetched"], first["inserted"], first["skipped"]), (15, 15, 0))
        self.assertEqual((second["fetched"], second["inserted"], second["skipped"]), (15, 0, 15))
        data = self.read("茅台", sort="hot")
        articles = {item["id"]: item for item in data["items"]}
        self.assertEqual(data["event_total"], 15)
        self.assertEqual(data["events"][0]["relation"], "direct")
        self.assertIn("换帅", articles[data["events"][0]["primary_id"]]["title"])
        for scope in ("stock", "industry", "market"):
            filtered = self.read(scope=scope)
            self.assertTrue(filtered["events"])
            self.assertTrue(all(event["scope"] == scope for event in filtered["events"]))
        original = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))["result"]["cmsArticleWebOld"]
        self.assertEqual(
            {item["url"]: item["raw_content"] for item in articles.values()},
            {item["url"]: item["content"] for item in original},
        )
        self.assertEqual(self.fetch("000001", snapshot=True).status_code, 422)
        self.assertEqual(self.read("000001")["total"], 0)
        self.assertEqual(self.client.get("/api/intel", params={"query": SUBJECT, "scope": "bad"}).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/stocks/SH600519/quote").headers["X-Data-Source"], "mock")

    def test_reprint_with_changed_headline_keeps_earliest_time_and_links(self):
        first = article("贵州茅台进出口公司换帅", EVENT_BODY, "notice", source="cninfo_ann")
        reprint = article("茅台旗下进出口公司迎来新董事长", EVENT_BODY + "公司已发布相关决定。", "report", hours=26)
        unrelated = article(
            "贵州茅台公布新的现金分红方案",
            "贵州茅台发布利润分配方案，拟向全体股东派发现金红利，分配预案将提交股东大会审议。",
            "dividend",
            hours=3,
        )
        with (
            patch.object(CninfoAnnAdapter, "fetch", return_value=[first]),
            patch.object(EastMoneyNewsAdapter, "fetch", return_value=[reprint, unrelated]),
        ):
            self.assertEqual(self.fetch().json()["inserted"], 3)
        data = self.read()
        self.assertEqual((data["event_total"], data["total"]), (2, 3))
        group = next(event for event in data["events"] if len(event["report_ids"]) == 2)
        self.assertEqual(group["first_published_at"], first.published_at)
        by_id = {item["id"]: item for item in data["items"]}
        self.assertEqual(by_id[group["primary_id"]]["url"], reprint.url)
        self.assertEqual({by_id[i]["url"] for i in group["report_ids"]}, {first.url, reprint.url})
        filtered = self.read(source="eastmoney_news")
        grouped_reprint = next(
            event for event in filtered["events"]
            if event["primary_id"] == group["primary_id"]
        )
        self.assertEqual(grouped_reprint["first_published_at"], first.published_at)
        self.assertEqual(len(grouped_reprint["report_ids"]), 1)

    def test_same_headline_second_source_is_kept_on_existing_database(self):
        first = article("贵州茅台进出口公司换帅", EVENT_BODY, "first")
        second = article(first.title, "<p>" + EVENT_BODY + "</p>", "second", source="cninfo_ann")
        with closing(sqlite3.connect(db.DB_PATH)) as conn:
            conn.executescript(db.SCHEMA.split("CREATE TABLE IF NOT EXISTS stock_intel_references")[0])
            conn.execute(
                """INSERT INTO stock_intel
                (stock_code, source, title, raw_content, clean_content, url, content_hash, published_at, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (SUBJECT, first.source, first.title, first.raw_content, EVENT_BODY, first.url,
                 make_hash(SUBJECT, first.title, first.published_at), first.published_at, first.published_at),
            )
            conn.commit()
        with patch.object(CninfoAnnAdapter, "fetch", return_value=[second]):
            self.assertEqual(self.fetch(source="cninfo_ann").json()["references_added"], 1)
            repeated = self.fetch(source="cninfo_ann").json()
            self.assertEqual(repeated["skipped"], 1)
            self.assertNotIn("references_added", repeated)
        self.assertEqual((self.read()["event_total"], self.read()["total"]), (1, 2))
        filtered = self.read(source="cninfo_ann")
        self.assertEqual(filtered["items"][0]["raw_content"], second.raw_content)
        self.assertEqual(filtered["items"][0]["url"], second.url)

    def test_updates_with_different_amounts_and_old_releases_stay_distinct(self):
        base = "贵州茅台公布最新现金分红计划，本次将按照股东持股数量对全体股东发放现金红利，详细方案将在后续公布。"
        reports = [
            article("贵州茅台现金分红20亿元", base, "first"),
            article("贵州茅台现金分红25亿元", base, "update", 2),
            article("贵州茅台现金分红20亿元", base, "old-title", 24 * 4),
        ]
        with patch.object(EastMoneyNewsAdapter, "fetch", return_value=reports):
            self.assertEqual(self.fetch(source="eastmoney_news").json()["inserted"], 3)
        self.assertEqual(self.read()["event_total"], 3)

    def test_almost_identical_coverage_with_conflicting_figures_is_not_grouped(self):
        base = "贵州茅台公布最新现金分红计划，本次将按照股东持股数量对全体股东发放现金红利，分配预案将提交股东大会审议。"
        reports = [
            article("贵州茅台公布现金分红方案", base + "总额为20亿元。", "first"),
            article("贵州茅台公告现金分红方案", base + "总额为25亿元。", "update", 2),
        ]
        with patch.object(EastMoneyNewsAdapter, "fetch", return_value=reports):
            self.fetch(source="eastmoney_news")
        self.assertEqual(self.read()["event_total"], 2)

    def test_reprint_does_not_refresh_an_old_event(self):
        now = datetime.now(CHINA_TZ).replace(tzinfo=None)
        old = article("贵州茅台进出口公司换帅", EVENT_BODY, "old")
        old.published_at = (now - timedelta(hours=48)).isoformat(" ", "minutes")
        recirculated = article("茅台旗下进出口公司迎来新董事长", EVENT_BODY, "new-link")
        recirculated.published_at = (now - timedelta(hours=2)).isoformat(" ", "minutes")
        recent = article(
            "贵州茅台公布现金分红计划",
            "贵州茅台公布了本财年的利润分配方案及拟分配红利总额。",
            "recent",
        )
        recent.published_at = (now - timedelta(hours=8)).isoformat(" ", "minutes")
        with patch.object(EastMoneyNewsAdapter, "fetch", return_value=[old, recirculated, recent]):
            self.fetch(source="eastmoney_news")
        data = self.read(sort="hot")
        by_id = {item["id"]: item for item in data["items"]}
        self.assertEqual(by_id[data["events"][0]["primary_id"]]["url"], recent.url)

    def test_rule_sentiment_events_and_traceable_evidence_on_api(self):
        self.fetch("SH600519", snapshot=True)
        data = self.read("茅台")
        self.assertIn("sentiment_index", data)
        self.assertEqual(data["sentiment_index"]["method"], "rule-lexicon-event-v1")
        self.assertEqual(data["sentiment_index"]["sample_count"], data["total"])
        for item in data["items"]:
            self.assertIn("sentiment_score", item)
            self.assertIn("sentiment_label", item)
            self.assertIn("sentiment_events", item)
            for event in item["sentiment_events"]:
                source = item["title"] if event["evidence_source"] == "title" else item["clean_content"]
                self.assertIn(event["evidence"], source)
        for event in data["events"]:
            self.assertIn("sentiment_label", event)
            self.assertIn("sentiment_events", event)

    def test_before_since_filter_news_and_events(self):
        self.fetch("SH600519", snapshot=True)
        full = self.read()
        before = self.read(before="2026-12-01 00:00")
        since = self.read(since="2026-12-07 00:00")
        self.assertLess(before["total"], full["total"])
        self.assertLess(since["total"], full["total"])
        self.assertTrue(all(item["published_at"] <= "2026-12-01 00:00" for item in before["items"]))
        self.assertTrue(all(item["published_at"] >= "2026-12-07 00:00" for item in since["items"]))
        self.assertGreater(before["event_total"], 0)
        self.assertGreater(since["event_total"], 0)


if __name__ == "__main__":
    unittest.main()
