"""Regression tests for source-owned Trends labels in the Telegram brief."""
import json
import unittest
from datetime import UTC, datetime

from radar.brief import build_brief
from radar.delivery import _message_text


NOW = datetime(2026, 12, 10, tzinfo=UTC)
QUERY_URL = "https://trends.google.com/trends/explore?geo=MY&q=polis"
FIRE_URL = "https://example.org/substation-fire"
TAX_URL = "https://example.org/unrelated-tax-story"


class FakeWriter:
    def write(self, _system, prompt):
        self.payload = json.loads(prompt)
        return json.dumps({
            "items": [
                # D-021 (Owner 2026-12-22): a bare search term gets its Chinese meaning, never a reason.
                {"id": "m1", "label": "警察", "why": "奖学金抵税引发关注"},
                {"id": "m2", "label": "变电站起火", "why": "变电站发生火灾"},
                {"id": "o1", "label": "体育赛程", "why": "比赛已经结束"},
            ],
            "ideas": [{"ids": ["m1"], "text": "试做奖学金税务咨询"}],
        }), "ok", "fake"


def snapshot():
    return {
        "malaysia": [
            {"title": "polis", "url": QUERY_URL, "volume_raw": "2000+", "geos": ["MY"],
             "context": {"title": "A new overseas scholarship tax credit", "url": TAX_URL}},
            {"title": "tnb fire", "url": "https://trends.google.com/trends/explore?geo=MY&q=tnb%20fire",
             "volume_raw": "1000+", "geos": ["MY"],
             "context": {"title": "Fire breaks out at TNB substation", "url": FIRE_URL}},
        ],
        "monitored_regions": [
            {"title": "sports schedule", "geos": ["SG"],
             "url": "https://trends.google.com/trends/explore?geo=SG&q=sports%20schedule"},
        ],
    }


class TrendSourceGuardTests(unittest.TestCase):
    def test_unrelated_headline_cannot_replace_query_in_telegram_or_archive(self):
        writer = FakeWriter()
        brief = build_brief(snapshot(), NOW, "offline-test", writer)
        html = "\n".join(brief.parts)
        plain = _message_text(html)
        row = next(row for row in brief.entries if row["title"] == "polis")
        self.assertEqual(("ai", "ok"), (brief.meta["mode"], brief.meta["status"]))
        self.assertNotIn("headline", writer.payload["malaysia"][0])
        self.assertTrue(writer.payload["malaysia"][0]["term_only"])
        self.assertNotIn("term_only", writer.payload["malaysia"][1])
        for unwanted in ("美国联邦税收", "奖学金", TAX_URL, "比赛已经结束"):
            self.assertNotIn(unwanted, html)
        self.assertIn("🔥 1. 警察（搜索词：polis） 🔗", plain)
        self.assertIn("2000+", plain)
        self.assertIn("q=polis", html)
        self.assertEqual((QUERY_URL, "2000+", "警察", "", ""),
                         tuple(row[k] for k in ("url", "metric", "label", "why", "context")))
        self.assertIn("体育赛程（搜索词：sports schedule）", plain)

    def test_matching_headline_keeps_context_and_original_query(self):
        brief = build_brief(snapshot(), NOW, "offline-test", FakeWriter())
        html = "\n".join(brief.parts)
        plain = _message_text(html)
        self.assertIn("搜索词：tnb fire", plain)
        self.assertIn("变电站发生火灾", plain)
        self.assertIn(FIRE_URL, html)

    def test_plain_output_never_links_unmatched_article(self):
        brief = build_brief(snapshot(), NOW, "offline-test")
        html = "\n".join(brief.parts)
        self.assertIn("警察（polis）", _message_text(html))
        self.assertNotIn(TAX_URL, html)
        self.assertIn(FIRE_URL, html)

    def test_one_search_word_found_in_the_headline_keeps_its_news(self):
        data = snapshot()
        data["malaysia"][0] = {"title": "fraud", "url": "https://trends.google.com/trends/explore?geo=MY&q=fraud",
                               "volume_raw": "2000+", "geos": ["MY"],
                               "context": {"title": "Police bust online fraud syndicate", "url": TAX_URL}}
        writer = FakeWriter()
        build_brief(data, NOW, "offline-test", writer)
        self.assertEqual("Police bust online fraud syndicate", writer.payload["malaysia"][0]["headline"])
        self.assertNotIn("term_only", writer.payload["malaysia"][0])

    def test_one_unlabelled_section_does_not_drop_all_chinese(self):
        class OnlyGlobal(FakeWriter):
            def write(self, _system, prompt):
                self.payload = json.loads(prompt)
                return json.dumps({"items": [{"id": "o1", "label": "体育赛程", "why": ""}], "ideas": []}), "ok", "f"

        brief = build_brief(snapshot(), NOW, "offline-test", OnlyGlobal())
        self.assertEqual("ai", brief.meta["mode"])
        self.assertIn("体育赛程", _message_text("\n".join(brief.parts)))
