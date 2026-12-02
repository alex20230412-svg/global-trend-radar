"""Regional weekly v2 and gold calculations (synthetic only)."""
from datetime import date, timedelta
from decimal import Decimal
import json
import unittest

from radar.delivery import _message_text
from radar.gold import bnm_cross, ecb_cross, kijang_mid, snapshot, display_blocks, weekly_stats
from radar.history import read_regional_daily_entries
from radar.storage import json_bytes
from radar.weekly import weekly_archive_key
from radar.weekly_v2 import _sentence, build_weekly_pair, prepare_weekly_pair, weekly_china_id

DAY = date(2026, 11, 29)
WEEK = "weekly-2026-W48"


class Store:
    def __init__(self):
        self.files = {}
    def read(self, key):
        return self.files.get(key)
    def publish(self, files, message):
        self.files.update(files)
    def seed(self, day, entries, *, main="SENT", china="SENT"):
        ident = f"daily-{day}"
        self.files[f"reports/{day:%Y/%m/%d}/{ident}.json"] = json_bytes({
            "parts": ["main"], "china_parts": ["china"], "brief_entries": entries})
        for suffix, status in (("", main), ("-china", china)):
            self.files[f"deliveries/{ident}{suffix}.json"] = json_bytes({
                "parts": [{"delivery_state": status}]})


def entry(section, key, title, **fields):
    return {"section": section, "key": key, "title": title,
            "url": f"https://example.org/{section}", **fields}


def visible(parts):
    return "\n".join(_message_text(part) for part in parts)


class Writer:
    def __init__(self):
        self.calls = 0
    def write(self, system, prompt):
        self.calls += 1
        rows = json.loads(prompt)
        items = [{"id": ident, "label": "中文合成标签", "why": "合成背景"} for ident in rows]
        return json.dumps({"items": items, "ideas": []}), "ok", "mock"


class RegionalTests(unittest.TestCase):
    def test_independent_delivery_and_sections(self):
        store = Store()
        items = [entry("malaysia", "a", "airline", label="航空话题", why="合成说明"),
                 entry("global", "g", "world", label="全球事件"),
                 entry("malaysia", "topic:体育赛事", "体育赛事"),
                 entry("china", "c", "中国热议合成"),
                 entry("cn_tv", "t", "合成电视剧"),
                 entry("cn_movie", "m", "合成电影"),
                 entry("cn_novel", "n", "合成小说"),
                 entry("cn_music", "s", "合成歌曲", artist="合成歌手"),
                 entry("cn_apps", "app", "合成应用")]
        store.seed(DAY - timedelta(days=1), items, china="UNKNOWN")
        store.seed(DAY, items, main="UNKNOWN")
        self.assertIsNone(read_regional_daily_entries(store, DAY))
        self.assertEqual(6, len(read_regional_daily_entries(store, DAY, china=True)))
        writer = Writer()
        main, china = build_weekly_pair(store, DAY, WEEK, writer=writer)
        self.assertEqual(1, writer.calls)
        self.assertIn("航空话题", visible(main))
        self.assertIn("合成说明", visible(main))
        self.assertIn("全球事件", visible(main))
        self.assertIn("不参与排名", visible(main))
        self.assertNotIn("合成电视剧", visible(main))
        self.assertIn("合成电视剧", visible(china))
        self.assertIn("合成歌手", visible(china))
        self.assertIn("1/7 天", visible(china))
        self.assertNotIn("航空话题", visible(china))

    def test_freeze_and_legacy_no_duplicate(self):
        store = Store()
        store.seed(DAY, [entry("malaysia", "x", "old")])
        main, cn = prepare_weekly_pair(store, DAY, WEEK)
        store.seed(DAY, [entry("malaysia", "y", "new")])
        self.assertEqual((main, cn), prepare_weekly_pair(store, DAY, WEEK))
        self.assertTrue(weekly_china_id(WEEK + "-china"))
        self.assertFalse(weekly_china_id(WEEK + "-china-extra"))
        legacy = Store()
        legacy.files[weekly_archive_key(WEEK)] = json_bytes({"parts": ["legacy"]})
        self.assertEqual((["legacy"], []), prepare_weekly_pair(legacy, DAY, WEEK))
        self.assertIsNone(legacy.read(weekly_archive_key(WEEK + "-china")))

    def test_missing_history_does_not_mark_new(self):
        store = Store()
        store.seed(DAY, [entry("malaysia", "x", "合成话题")])
        main, _ = build_weekly_pair(store, DAY, WEEK)
        self.assertIn("暂不标记新上榜", visible(main))
        self.assertNotIn("🆕", visible(main))
        for i in range(7, 14):
            store.seed(DAY - timedelta(days=i), [entry("malaysia", "old", "旧话题")])
        main, _ = build_weekly_pair(store, DAY, WEEK)
        self.assertIn("🆕", visible(main))


class GoldTests(unittest.TestCase):
    def values(self, day=DAY):
        return snapshot(day, my={"date":"2026-11-27","buy":"16000","sell":"17000"},
                        cn={"date":"2026-11-27","price":"880","source":"合成","quote_type":"交易所价"},
                        fx={"date":"2026-11-27","source":"BNM 17:00","usd_myr":"4.2","usd_cny":"7.2"})
    def test_currency_direction_and_precision(self):
        self.assertEqual((Decimal("4.2"),Decimal("7")), bnm_cross("4.2","0.6"))
        self.assertEqual((Decimal("4"),Decimal("7")), ecb_cross("1.1","4.4","7.7"))
        self.assertEqual(Decimal("530.46"), kijang_mid("16000","17000").quantize(Decimal(".01")))
        value = self.values()
        self.assertGreater(Decimal(value["difference_usd"]), 0)
        self.assertIn("不等于套利利润", display_blocks(value)[0][1])
        with self.assertRaises(ValueError):
            kijang_mid("20","10")
        with self.assertRaises(ValueError):
            bnm_cross("4.2","0")

    def test_stale_missing_and_dedup(self):
        value = self.values()
        stale = self.values(DAY + timedelta(days=4))
        self.assertIsNone(stale["difference_usd"])
        self.assertIsNone(snapshot(DAY)["difference_usd"])
        stats = weekly_stats([value, value], "my", DAY-timedelta(days=6), DAY)
        self.assertEqual(1, stats["count"])
        self.assertIsNone(stats["change"])


class DisplayTests(unittest.TestCase):
    """Problems seen in the first real weekly preview (2026-12-02)."""

    def test_no_filler_note_and_app_names_without_taglines(self):
        store = Store()
        store.seed(DAY, [entry("malaysia", "a", "court"),
                         entry("music", "s", "Selesa", artist="Hael Husaini"),
                         entry("apps", "p", "Pinduoduo - Shop and save"),
                         entry("cn_apps", "d", "抖音商城-下单返积分、退货包运费"),
                         entry("cn_tv", "t", "九门")])
        main, china = build_weekly_pair(store, DAY, WEEK)
        for text in (visible(main), visible(china)):
            self.assertNotIn("背景待核实", text)
        self.assertIn(" 抖音商城\n", visible(china))
        self.assertIn("抖音商城-下单返积分、退货包运费 · 1 天", visible(china))
        self.assertIn(" Pinduoduo\n", visible(main))
        self.assertIn("Selesa — Hael Husaini · 1 天 🔗", visible(main))

    def test_ideas_are_whole_sentences(self):
        short = "可先访谈社区活动参与者，了解报名难点。"
        self.assertEqual(short, _sentence(short))
        long = "跨境电商平台在东南亚持续活跃，可考虑为本地小商家提供上架和客服代运营服务。" + "并且" * 40
        self.assertEqual("跨境电商平台在东南亚持续活跃，可考虑为本地小商家提供上架和客服代运营服务。", _sentence(long))
        self.assertEqual("", _sentence("没有句号" * 40))
