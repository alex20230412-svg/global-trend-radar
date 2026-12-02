"""Malaysia gold line in the Malaysia daily (D-018): synthetic BNM responses only."""
from datetime import UTC, date, datetime
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from radar.brief import build_brief
from radar.delivery import _message_text
from radar.gold import (
    BNM_USD_URL, DATAGOV_USD_URL, KIJANG_URL, fetch_my_gold, gold_probe_line, load_gold_config,
    my_gold_block, my_gold_view, parse_bnm_usd, parse_datagov_usd, parse_kijang,
)
from radar.source_http import BNM_API_ACCEPT, BNM_API_HOST, HOSTS, SourceError

NOW = datetime(2026, 12, 3, 0, 40, tzinfo=UTC)  # 08:40 MYT
DAY = date(2026, 12, 3)


def kijang(day="2026-12-02", buy=16544, sell=17241):
    return json.dumps({"data": {"effective_date": day, "one_oz": {"buying": buy, "selling": sell},
                                "half_oz": {"buying": 8272, "selling": 8783}},
                       "meta": {"total_result": 1}}).encode()


def bnm_usd(day="2026-12-02", middle=4.178):
    return json.dumps({"data": {"currency_code": "USD", "unit": 1, "rate": {
        "date": day, "buying_rate": 4.175, "selling_rate": 4.181, "middle_rate": middle}},
        "meta": {"quote": "rm", "session": "1700"}}).encode()


def datagov(day="2026-12-02"):
    return json.dumps([{"date": day, "rate_type": "middle", "usd": 4.18, "cny": 0.58},
                       {"date": "2026-12-01", "rate_type": "middle", "usd": 4.2}]).encode()


class ParseTests(unittest.TestCase):
    def test_kijang_newest_row_and_mid_per_gram(self):
        rows = json.dumps({"data": [json.loads(kijang("2026-12-01"))["data"],
                                    json.loads(kijang("2026-12-02", 16600, 17300))["data"]]}).encode()
        self.assertEqual({"date": "2026-12-02", "buy": "16600", "sell": "17300"}, parse_kijang(rows))
        view = my_gold_view({"my": parse_kijang(kijang()), "fx": None}, DAY)
        self.assertEqual(Decimal("543.08"), view["rm_g"].quantize(Decimal(".01")))  # (16544+17241)/2/31.105

    def test_kijang_rejects_bad_numbers(self):
        for body in (kijang(buy=17241, sell=16544), kijang(buy=100, sell=17241), kijang(buy=1, sell=2),
                     b"<html>", json.dumps({"data": {}}).encode()):
            with self.assertRaises(ValueError):
                parse_kijang(body)

    def test_usd_rates_and_inverted_quote(self):
        self.assertEqual({"date": "2026-12-02", "source": "BNM 17:00", "usd_myr": "4.178"}, parse_bnm_usd(bnm_usd()))
        self.assertEqual("4.18", parse_datagov_usd(datagov())["usd_myr"])
        with self.assertRaises(ValueError):
            parse_bnm_usd(bnm_usd(middle=0.2393))  # quote=fx by mistake
        no_middle = json.loads(bnm_usd())
        del no_middle["data"]["rate"]["middle_rate"]
        self.assertEqual(Decimal("4.178"), Decimal(parse_bnm_usd(json.dumps(no_middle).encode())["usd_myr"]))


class FetchTests(unittest.TestCase):
    def loader(self, answers):
        calls = []

        def load(url):
            calls.append(url)
            answer = answers[url]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return load, calls

    def test_bnm_first_then_open_data_fallback(self):
        load, calls = self.loader({KIJANG_URL: kijang(), BNM_USD_URL: SourceError("http_404"),
                                   DATAGOV_USD_URL: datagov()})
        value = fetch_my_gold(NOW, load=load)
        self.assertEqual([KIJANG_URL, BNM_USD_URL, DATAGOV_USD_URL], calls)
        self.assertEqual("fx_datagov", value["fx"]["via"])
        self.assertEqual({"fx_bnm": "http_404"}, value["errors"])
        self.assertIn("usd_g=", gold_probe_line(value, DAY))

    def test_never_raises(self):
        load, _ = self.loader({KIJANG_URL: SourceError("robots_denied"), BNM_USD_URL: b"{}",
                               DATAGOV_USD_URL: RuntimeError("boom")})
        value = fetch_my_gold(NOW, load=load)
        self.assertIsNone(value["my"])
        self.assertEqual("robots_denied", value["errors"]["kijang"])
        self.assertEqual("unavailable", my_gold_view(value, DAY)["state"])
        self.assertIn("kijang=robots_denied", gold_probe_line(value, DAY))

    def test_bnm_host_and_accept_header_only_for_data(self):
        self.assertIn(BNM_API_HOST, HOSTS)
        self.assertEqual("application/vnd.BNM.API.v1+json", BNM_API_ACCEPT)


class BlockTests(unittest.TestCase):
    def value(self, gold_day="2026-12-02", fx_day="2026-12-02"):
        return {"my": parse_kijang(kijang(gold_day)), "fx": {**parse_bnm_usd(bnm_usd(fx_day)), "via": "fx_bnm"}}

    def test_fresh_block_has_ringgit_and_dollars(self):
        html, text = my_gold_block(self.value(), DAY)
        self.assertIn("每克 RM543.08 ≈ US$129.99", text)
        self.assertIn("12/2 报价", text)
        self.assertIn("1 USD = RM4.1780", text)
        self.assertIn("Bank Negara Malaysia", text)
        self.assertIn('href="https://data.bnm.gov.my/terms-of-use"', html)
        self.assertNotIn("CN", text)

    def test_stale_missing_and_switched_off(self):
        self.assertIn("已超过 4 天", my_gold_block(self.value("2026-11-27"), DAY)[1])
        no_fx = my_gold_block(self.value(fx_day="2026-11-20"), DAY)[1]
        self.assertNotIn("US$", no_fx)
        self.assertIn("美元汇率暂缺", no_fx)
        self.assertIn("读不到", my_gold_block({"my": None}, DAY)[1])
        self.assertIsNone(my_gold_block(None, DAY))

    def test_only_in_the_malaysia_message(self):
        block = my_gold_block(self.value(), DAY)
        snapshot = {"generated_at": NOW.isoformat(), "coverage": [], "malaysia": [], "global": [],
                    "fresh": [], "news": [], "platforms": [], "weather": []}
        brief = build_brief(snapshot, NOW, "daily-2026-12-03", gold_block=block)
        main = "\n".join(_message_text(part) for part in brief.parts)
        china = "\n".join(_message_text(part) for part in brief.china_parts)
        self.assertIn("🪙 金价", main)
        self.assertNotIn("🪙", china)
        self.assertLess(main.index("🪙 金价"), main.index("新闻和天气"))
        without = "\n".join(_message_text(part) for part in build_brief(snapshot, NOW, "daily-2026-12-03").parts)
        self.assertNotIn("🪙", without)


class ConfigTests(unittest.TestCase):
    def test_repository_config_is_off_and_has_no_china_source(self):
        config = load_gold_config()
        self.assertIsNone(config["china_source"])
        self.assertEqual(4, config["max_age_days"])

    def test_china_source_is_refused(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "gold.yaml"
            path.write_text("enabled: true\nmy_source: x\nfx_source: y\nfx_fallback: z\n"
                            "china_source: sge\nmax_age_days: 4\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_gold_config(path)


if __name__ == "__main__":
    unittest.main()
