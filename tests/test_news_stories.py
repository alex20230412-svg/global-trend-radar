"""Multi-outlet stories (D-019): synthetic headlines and a fake model only."""
from datetime import UTC, datetime, timedelta
import json
import unittest
from unittest.mock import patch

from radar import pipeline
from radar.brief import build_brief
from radar.delivery import _message_text
from radar.news import NEWS_SCHEMA, already_pushed, group_stories, headline_pool, pushed_record
from radar.storage import json_bytes

NOW = datetime(2026, 12, 3, 4, 40, tzinfo=UTC)  # 12:40 MYT


def head(title, url, publisher, source_id, hours=1):
    return {"title": title, "url": url, "source_id": source_id, "publisher": publisher, "language": "en",
            "published_at": (NOW - timedelta(hours=hours)).isoformat()}


POOL = [
    head("Three men arrested over leaked SPM 2026 question papers", "https://mm.example/1", "malay mail", "malay_mail"),
    head("SPM bocor: 8 kertas dijadual semula", "https://fmt.example/1", "free malaysia today", "fmt"),
    head("Over 400k SPM candidates face resits after leak", "https://mk.example/1", "malaysiakini", "malaysiakini"),
    head("6科8试卷泄题明年须重考", "https://mkzh.example/1", "malaysiakini", "malaysiakini_zh"),
    head("SPM Paper Leak A Betrayal of Trust", "https://bn.example/1", "bernama", "bernama"),
    head("Tunku Nazaruddin files suit at High Court", "https://mk.example/2", "malaysiakini", "malaysiakini"),
    head("Negeri Sembilan ruler dispute goes to court", "https://fmt.example/2", "free malaysia today", "fmt"),
    head("Old story", "https://mm.example/old", "malay mail", "malay_mail", hours=30),
]


class FakeWriter:
    """Answers the brief call and the news call; records which schema each call asked for."""

    def __init__(self, stories, brief=None):
        self.stories, self.brief, self.calls = stories, brief, []

    def write(self, system, prompt, schema=None):
        self.calls.append(schema)
        if schema is NEWS_SCHEMA:
            return json.dumps({"stories": self.stories}), "ok", "fake"
        if self.brief is None:
            return None, "http_429", "fake"
        return json.dumps(self.brief), "ok", "fake"


SPM = {"ids": ["h1", "h2", "h3", "h4", "h5"], "label": "SPM 试卷泄题", "why": "多科试卷外泄，考生须重考，警方已逮捕嫌犯"}
RULER = {"ids": ["h6", "h7"], "label": "森州严端之争上法庭", "why": "东姑纳扎鲁丁入禀高庭"}


class GroupTests(unittest.TestCase):
    def test_counts_publishers_from_our_records(self):
        pool = headline_pool({"news_pool": POOL}, NOW)
        self.assertEqual(7, len(pool))  # the 30-hour-old headline is left out
        stories, status = group_stories(pool, FakeWriter([RULER, SPM]))
        self.assertEqual("ok", status)
        self.assertEqual(["SPM 试卷泄题", "森州严端之争上法庭"], [story["label"] for story in stories])
        # Malaysiakini English and Chinese are one publisher.
        self.assertEqual(4, stories[0]["count"])
        self.assertEqual(["马新社", "FMT", "马来邮报", "当今大马"], stories[0]["outlets"])

    def test_refuses_invented_ids_numbers_and_double_use(self):
        pool = headline_pool({"news_pool": POOL}, NOW)
        bad = [
            {"ids": ["h1", "h99"], "label": "假新闻", "why": ""},                       # one real outlet only
            {"ids": ["h1", "h2"], "label": "500 人被捕", "why": "x"},                    # number not in titles
            {"ids": ["h3", "h4"], "label": "同一家媒体", "why": ""},                    # Malaysiakini twice
            {"ids": ["h1", "h5"], "label": "SPM 泄题", "why": "有 99 人涉案"},           # why dropped, label kept
            {"ids": ["h1", "h2"], "label": "重复使用", "why": ""},                      # h1 already used
        ]
        stories, _ = group_stories(pool, FakeWriter(bad))
        self.assertEqual([("SPM 泄题", "", 2)], [(s["label"], s["why"], s["count"]) for s in stories])

    def test_failures_mean_no_stories(self):
        pool = headline_pool({"news_pool": POOL}, NOW)

        class Broken:
            def write(self, system, prompt):  # an old writer without the schema argument
                return "{}", "ok", None

        self.assertEqual([], group_stories(pool, Broken())[0])
        self.assertEqual(([], "no_writer"), group_stories(pool, None))
        self.assertEqual([], group_stories(pool, FakeWriter("not a list"))[0])


def snapshot(**extra):
    return {"generated_at": NOW.isoformat(), "coverage": [], "malaysia": [], "global": [], "fresh": [],
            "platforms": [], "weather": [], "news_pool": POOL, **extra}


class BriefTests(unittest.TestCase):
    def test_story_rows_and_news_order(self):
        local = [{"title": "Trump clears Syria for military assistance", "url": "https://fmt.example/9",
                  "source_id": "fmt"}]
        writer = FakeWriter([SPM, RULER])
        brief = build_brief(snapshot(local_news=local), NOW, "daily-2026-12-03", writer)
        text = "\n".join(_message_text(part) for part in brief.parts)
        self.assertIn(" 1     4家  SPM 试卷泄题 📰", text)
        self.assertIn("📰 1. SPM 试卷泄题 · 多科试卷外泄，考生须重考，警方已逮捕嫌犯（4 家在报：马新社、", text)
        news = text[text.index("新闻和天气"):]
        self.assertLess(news.index("森州严端之争上法庭"), news.index("Trump clears Syria"))
        self.assertIn("（2 家在报）", news)
        self.assertNotIn("SPM 试卷泄题", news)  # already in the hot list
        self.assertEqual(["spm 试卷泄题", "森州严端之争上法庭"], [record["key"] for record in brief.stories])
        self.assertEqual([None, NEWS_SCHEMA], writer.calls)
        self.assertEqual("ok", brief.meta["news_status"])
        self.assertNotIn("📰", "\n".join(_message_text(part) for part in brief.china_parts))

    def test_trend_row_already_carrying_the_story_wins(self):
        trend = [{"title": "spm leak", "volume_raw": "2000+", "url": "https://mm.example/1", "geo": "MY",
                  "related": []}]
        brief = build_brief(snapshot(malaysia=trend), NOW, "daily-2026-12-03", FakeWriter([SPM]))
        self.assertNotIn("📰", "\n".join(_message_text(part) for part in brief.parts))

    def test_without_stories_the_brief_is_unchanged(self):
        plain = build_brief(snapshot(news_pool=[]), NOW, "daily-2026-12-03")
        self.assertNotIn("📰", "\n".join(_message_text(part) for part in plain.parts))
        self.assertEqual("no_headlines", plain.meta["news_status"])
        self.assertEqual([], plain.stories)


class MemoryStore:
    size_kib = 5

    def __init__(self):
        self.files = {}

    def read(self, key):
        return self.files.get(key)

    def publish(self, files, message):
        self.files.update(files)


class FakeReport:
    def __init__(self):
        self.snapshot = {"news_pool": POOL}


class AlertTests(unittest.TestCase):
    def run_alert(self, store, stories, report_id="news-2026-12-03-12"):
        with patch.object(pipeline, "_build_from_store",
                          return_value=(FakeReport(), [{"source_id": "fmt"}], {})):
            return pipeline.prepare_news_alert(store, [], {"fmt"}, NOW, report_id, writer=FakeWriter(stories))

    def test_alert_rejects_two_outlets_and_is_frozen(self):
        store = MemoryStore()
        parts = self.run_alert(store, [SPM, RULER])
        text = "\n".join(_message_text(part) for part in parts)
        self.assertTrue(text.startswith("📰 多家媒体在报 · 12/3 12:40\n\nSPM 试卷泄题（4 家）\n"), text)
        self.assertIn("\n马新社 · FMT · 马来邮报 · 当今大马\n", text)
        self.assertNotIn("分段", text)
        self.assertNotIn("森州", text)  # two outlets: not enough for an alert
        self.assertEqual(3, text.count("） 🔗"))
        for outlet in ("（马来邮报）", "（FMT）", "（当今大马）"):  # newest three outlets, one link each
            self.assertIn(outlet, text)
        self.assertTrue(text.endswith("AI 归类和翻译，可能有误"))
        saved = json.loads(store.files["reports/2026/12/03/news-2026-12-03-12.json"])
        self.assertEqual(["spm 试卷泄题"], [story["key"] for story in saved["stories"]])
        self.assertEqual(parts, self.run_alert(store, []))  # rerun in the same hour: same parts

    def test_story_already_in_the_daily_or_an_earlier_alert_is_not_repeated(self):
        store = MemoryStore()
        record = pushed_record({"label": "SPM 泄题案", "count": 4,
                                "headlines": [{"url": "https://fmt.example/1"}]})
        store.files["reports/2026/12/03/daily-2026-12-03.json"] = json_bytes({"news_stories": [record]})
        self.assertEqual([], self.run_alert(store, [SPM]))
        saved = json.loads(store.files["reports/2026/12/03/news-2026-12-03-12.json"])
        self.assertEqual([{"label": "SPM 试卷泄题", "count": 4, "pushed": True}], saved["candidates"])
        self.assertEqual([], self.run_alert(store, [SPM], "news-2026-12-03-18"))

    def test_number_the_titles_lack_drops_only_the_explanation(self):
        pool = headline_pool({"news_pool": POOL}, NOW)
        stories, _ = group_stories(pool, FakeWriter([{**SPM, "why": "警方逮捕五人"}]))
        self.assertEqual("", stories[0]["why"])
        brief = build_brief(snapshot(), NOW, "daily-2026-12-03", FakeWriter([{**SPM, "why": "警方逮捕五人"}]))
        self.assertIn("📰 1. SPM 试卷泄题 · 4 家在报：", "\n".join(_message_text(part) for part in brief.parts))

    def test_name_match_also_counts(self):
        self.assertTrue(already_pushed({"label": "SPM 试卷泄题", "headlines": [{"url": "https://x/1"}]},
                                       [{"key": "spm 试卷泄题", "urls": []}]))


if __name__ == "__main__":
    unittest.main()


class LiveActionTests(unittest.TestCase):
    """The news-alert action through live._report, with a fake Telegram."""

    def setUp(self):
        self.store, self.sent = MemoryStore(), []
        from radar.delivery import TelegramClient
        self.telegram = TelegramClient("1:" + "a" * 35, "1357", request=self.request)

    def request(self, _token, method, payload):
        self.sent.append(method)
        chat = {"id": 1357, "type": "private"}
        return 200, {"ok": True, "result": chat if method == "getChat" else {"chat": chat, "message_id": 4}}

    def run_action(self, stories):
        from contextlib import redirect_stdout
        import io
        from radar import live
        env = {"GITHUB_EVENT_NAME": "workflow_dispatch", "RADAR_STAGE": "c-scheduled",
               "RADAR_REPORT_ACTION": "news-alert"}
        out = io.StringIO()
        with (
            patch.object(live, "_telegram", return_value=self.telegram),
            patch.object(live, "_writer", return_value=FakeWriter(stories)),
            patch.object(live, "_send_china_message") as china,
            patch.object(live, "_send_youtube_supplement") as youtube,
            patch.object(pipeline, "_build_from_store", return_value=(FakeReport(), [{"source_id": "fmt"}], {})),
            redirect_stdout(out),
        ):
            code = live._report(self.store, [], {"fmt"}, env, "news-test", NOW, NOW, None)
            china.assert_not_called()
            youtube.assert_not_called()
        return code, out.getvalue()

    def test_sends_once_and_stays_quiet_without_news(self):
        code, out = self.run_action([SPM])
        self.assertEqual(0, code)
        self.assertIn("report delivery=SENT", out)
        self.assertIn("news status=sent", out)
        self.assertIsNotNone(self.store.read("deliveries/news-2026-12-03-12.json"))
        count = self.sent.count("sendMessage")
        self.assertEqual((0, ), self.run_action([SPM])[:1])  # rerun: same ledger, nothing new sent
        self.assertEqual(count, self.sent.count("sendMessage"))

    def test_nothing_new_sends_nothing(self):
        code, out = self.run_action([RULER])
        self.assertEqual(0, code)
        self.assertIn("news status=none", out)
        self.assertEqual([], self.sent)


class PoolTests(unittest.TestCase):
    def test_pool_keeps_headlines_that_left_a_feed_earlier_in_the_day(self):
        from radar.scoring import load_scoring, rank_observations

        def row(title, url, source, slot):
            stamp = (NOW - timedelta(hours=slot)).isoformat()
            return {"source_id": source, "kind": "news", "geo": "MY", "title": title, "url": url,
                    "observed_at": stamp, "slot": stamp, "published_at": stamp, "language": "en"}

        rows = [row("SPM paper leak betrayal", "https://bn.example/1", "bernama", 6),
                row("Ruler files suit", "https://bn.example/2", "bernama", 0),
                row("SPM leak suspects held", "https://mm.example/1", "malay_mail", 0)]
        coverage = {source: {"source_id": source, "kind": "news", "geo": "MY", "status": "ok",
                             "observed_at": NOW.isoformat()} for source in ("bernama", "malay_mail")}
        ranking = rank_observations(rows, coverage, NOW, load_scoring(), {})
        self.assertEqual({"https://bn.example/1", "https://bn.example/2", "https://mm.example/1"},
                         {head["url"] for head in ranking["news_pool"]})


class TranslationTests(unittest.TestCase):
    def test_alert_titles_are_chinese_and_numbers_are_checked(self):
        story = {**SPM, "titles": [
            {"id": "h1", "zh": "霹雳三名男子因泄露 SPM 2026 试卷被捕"},   # Three → 三: same number
            {"id": "h2", "zh": "SPM 泄题：9 份试卷改期"},                   # 9 is not in the title (8)
            {"id": "h99", "zh": "不存在"},
        ]}
        stories, _ = group_stories(headline_pool({"news_pool": POOL}, NOW), FakeWriter([story]))
        by_url = {head["url"]: head["zh"] for head in stories[0]["headlines"]}
        self.assertEqual("霹雳三名男子因泄露 SPM 2026 试卷被捕", by_url["https://mm.example/1"])
        self.assertEqual("", by_url["https://fmt.example/1"])
        from radar.news import alert_blocks
        text = "\n".join(plain for _, plain in alert_blocks(stories, NOW.astimezone(pipeline.MYT)))
        self.assertIn("霹雳三名男子因泄露 SPM 2026 试卷被捕（马来邮报） 🔗", text)
        self.assertIn("SPM bocor: 8 kertas dijadual semula（FMT） 🔗", text)  # no checked translation: original

    def test_chinese_numerals_match_digits(self):
        from radar.brief import numbers
        self.assertEqual({"2"}, numbers("两名女子丧命"))
        self.assertEqual({"23", "2026"}, numbers("二十三人 2026"))
        self.assertLessEqual(numbers("两名女子在联邦大道车祸中丧命"), numbers("2 wanita maut kemalangan"))
        self.assertLessEqual(numbers("警方逮捕三人"), numbers("Three men arrested"))
        self.assertFalse(numbers("警方逮捕五人") <= numbers("Three men arrested"))


class BusyModelTests(unittest.TestCase):
    def test_one_patient_retry_when_gemini_is_busy(self):
        pool = headline_pool({"news_pool": POOL}, NOW)
        answers = [(None, "http_503", "a"), (json.dumps({"stories": [SPM]}), "ok", "b")]
        waits = []

        class Busy:
            def write(self, system, prompt, schema=None):
                return answers.pop(0)

        stories, status = group_stories(pool, Busy(), sleep=waits.append)
        self.assertEqual(("ok", [45]), (status, waits))
        self.assertEqual("SPM 试卷泄题", stories[0]["label"])

        class Down:
            def write(self, system, prompt, schema=None):
                return None, "http_503", "a"

        self.assertEqual(([], "http_503_retried"), group_stories(pool, Down(), sleep=lambda _: None))
        self.assertEqual(([], "http_401"), group_stories(pool, type("Key", (), {
            "write": lambda self, *a, **k: (None, "http_401", "a")})(), sleep=self.fail))

    def test_pool_keeps_the_newest_forty_per_outlet(self):
        many = [head(f"FMT story {n}", f"https://fmt.example/{n}", "free malaysia today", "fmt", hours=n / 10)
                for n in range(60)]
        pool = headline_pool({"news_pool": many}, NOW)
        self.assertEqual(40, len(pool))
        self.assertEqual("https://fmt.example/0", pool[0]["url"])

    def test_three_outlets_alert_regardless_of_morning_grouping(self):
        store = MemoryStore()
        store.files["reports/2026/12/03/daily-2026-12-03.json"] = json_bytes(
            {"brief": {"news_status": "http_503"}, "news_stories": []})
        three = {"ids": ["h1", "h2", "h6"], "label": "三家报道的事", "why": ""}
        with patch.object(pipeline, "_build_from_store", return_value=(FakeReport(), [{"source_id": "fmt"}], {})):
            parts = pipeline.prepare_news_alert(store, [], {"fmt"}, NOW, "news-2026-12-03-12",
                                                writer=FakeWriter([three]))
        self.assertIn("三家报道的事（3 家）", "\n".join(_message_text(part) for part in parts))
        store = MemoryStore()
        store.files["reports/2026/12/03/daily-2026-12-03.json"] = json_bytes(
            {"brief": {"news_status": "ok"}, "news_stories": []})
        with patch.object(pipeline, "_build_from_store", return_value=(FakeReport(), [{"source_id": "fmt"}], {})):
            parts = pipeline.prepare_news_alert(store, [], {"fmt"}, NOW, "news-2026-12-03-12",
                                                writer=FakeWriter([three]))
        self.assertIn("三家报道的事（3 家）", "\n".join(_message_text(part) for part in parts))


class BalancedPoolTests(unittest.TestCase):
    def test_high_volume_feed_does_not_evict_older_other_publishers(self):
        from radar.scoring import load_scoring, rank_observations
        def row(source, index, age):
            stamp = (NOW - timedelta(minutes=age)).isoformat()
            return {"source_id": source, "kind": "news", "geo": "MY", "title": f"synthetic {source} {index}",
                    "url": f"https://example.org/{source}/{index}", "observed_at": stamp,
                    "slot": stamp, "published_at": stamp, "language": "en"}
        rows = [row("fmt", i, i) for i in range(240)]
        rows += [row("bernama", i, 300+i) for i in range(30)]
        rows += [row("malay_mail", i, 400+i) for i in range(30)]
        rows += [row("malaysiakini", i, 500+i) for i in range(30)]
        rows += [row("malaysiakini_zh", i, 600+i) for i in range(30)]
        coverage = {source: {"source_id": source, "kind": "news", "geo": "MY", "status": "ok",
                             "observed_at": NOW.isoformat()} for source in
                    ("fmt", "bernama", "malay_mail", "malaysiakini", "malaysiakini_zh")}
        pool = rank_observations(rows, coverage, NOW, load_scoring(), {})["news_pool"]
        from collections import Counter
        self.assertEqual({"free malaysia today":40, "bernama":30, "malay mail":30, "malaysiakini":40},
                         dict(Counter(r["publisher"] for r in pool)))
        config = {**load_scoring(), "news_pool_limit": 8}
        small = rank_observations(rows, coverage, NOW, config, {})["news_pool"]
        self.assertEqual({2}, set(Counter(r["publisher"] for r in small).values()))
        self.assertEqual(8, len(small))
