"""Gold primitives. Only the Malaysia block (D-018) reads a provider: BNM, nothing in China.

All values are Decimal, and snapshots are JSON-compatible. No model involvement.
"""
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from html import escape
import json
from pathlib import Path

import httpx
import yaml

GRAMS_PER_COIN = Decimal("31.105")
MAX_AGE_DAYS = 4


def positive(value):
    if isinstance(value, bool):
        raise ValueError("invalid_gold_number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("invalid_gold_number") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError("invalid_gold_number")
    return number


def date_value(value):
    if not isinstance(value, str):
        raise ValueError("invalid_gold_date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("invalid_gold_date")
    return parsed


def kijang_mid(buy, sell):
    buy, sell = positive(buy), positive(sell)
    if sell < buy:
        raise ValueError("gold_spread_reversed")
    with localcontext() as context:
        context.prec = 28
        return (buy + sell) / 2 / GRAMS_PER_COIN


def bnm_cross(myr_per_usd, myr_per_cny):
    usd, cny = positive(myr_per_usd), positive(myr_per_cny)
    return usd, usd / cny


def ecb_cross(usd_per_eur, myr_per_eur, cny_per_eur):
    usd = positive(usd_per_eur)
    return positive(myr_per_eur) / usd, positive(cny_per_eur) / usd


def _fresh(day, stamp):
    age = (day - date_value(stamp)).days
    if age < 0:
        raise ValueError("future_gold_date")
    return age <= MAX_AGE_DAYS


def snapshot(day, *, my=None, cn=None, fx=None):
    """Freeze normalized observations. The China provider must be separately cleared.

    my: {date,buy,sell}; cn: {date,price,source,quote_type}; fx: {date,source,usd_myr,usd_cny}.
    Inputs are already validated provider observations, not raw untrusted HTTP responses.
    Missing or stale quotes never become zero, and no difference is shown when any is stale.
    """
    result = {"date": day.isoformat(), "my": None, "cn": None, "fx": None,
              "difference_usd": None, "difference_pct": None, "difference_myr": None}
    if my is not None:
        result["my"] = {"date": my["date"], "price": str(kijang_mid(my["buy"], my["sell"])),
                        "buy_per_oz": str(positive(my["buy"])), "sell_per_oz": str(positive(my["sell"])),
                        "source": "BNM Kijang Emas", "quote_type": "金币中间价",
                        "fresh": _fresh(day, my["date"]), "usd_g": None}
    if cn is not None:
        if not cn.get("source") or not cn.get("quote_type"):
            raise ValueError("gold_source_required")
        result["cn"] = {"date": cn["date"], "price": str(positive(cn["price"])),
                        "source": str(cn["source"]), "quote_type": str(cn["quote_type"]),
                        "fresh": _fresh(day, cn["date"]), "usd_g": None}
    if fx is not None:
        if fx.get("source") not in {"BNM 17:00", "ECB"}:
            raise ValueError("gold_fx_source_invalid")
        result["fx"] = {"date": fx["date"], "source": fx["source"],
                        "usd_myr": str(positive(fx["usd_myr"])),
                        "usd_cny": str(positive(fx["usd_cny"])), "fresh": _fresh(day, fx["date"])}
    if result["fx"] and result["fx"]["fresh"]:
        for region, rate in (("my", "usd_myr"), ("cn", "usd_cny")):
            if result[region] and result[region]["fresh"]:
                result[region]["usd_g"] = str(positive(result[region]["price"]) / positive(result["fx"][rate]))
    if all(result[region] and result[region]["usd_g"] is not None for region in ("my", "cn")):
        my_usd, cn_usd = (positive(result[region]["usd_g"]) for region in ("my", "cn"))
        difference = my_usd - cn_usd
        result["difference_usd"] = str(difference)
        result["difference_pct"] = str(difference / my_usd * 100)
        result["difference_myr"] = str(difference * positive(result["fx"]["usd_myr"]))
    return result


def display_blocks(value):
    """A shared deterministic block for both daily messages; no AI arithmetic."""
    title = "🪙 投资金 999.9 每克"
    lines = []
    for key, country, currency in (("my", "MY", "RM"), ("cn", "CN", "CNY")):
        row = value.get(key)
        if not row:
            lines.append(f"{country} 暂无有效报价")
            continue
        usd = f" US${Decimal(row['usd_g']):.2f}" if row.get("usd_g") is not None else ""
        stale = " · 过期" if not row["fresh"] else ""
        lines.append(f"{country} {currency}{Decimal(row['price']):.2f}{usd}")
        lines.append(f"{row['date']} · {row['source']} · {row['quote_type']}{stale}")
    fx = value.get("fx")
    if fx:
        lines.append(f"汇率 {fx['source']} {fx['date']}" + (" · 过期" if not fx["fresh"] else ""))
        lines.append(f"1 USD = RM{Decimal(fx['usd_myr']):.4f} / CNY{Decimal(fx['usd_cny']):.4f}")
    else:
        lines.append("汇率暂缺")
    if value.get("difference_usd") is not None:
        lines.append(f"MY-CN US${Decimal(value['difference_usd']):+.2f}/g "
                     f"({Decimal(value['difference_pct']):+.2f}%)")
        lines.append(f"折合 RM{Decimal(value['difference_myr']):+.2f}/g")
        lines.append("正值：中国较低；负值：中国较高。报价口径不同，不等于套利利润。")
    else:
        lines.append("报价或汇率不足/过期，不计算差价。")
    if value.get("my") or (fx and fx["source"] == "BNM 17:00"):
        lines.append("Source: Bank Negara Malaysia")
        lines.append("Data and information are subject to Terms of Use for BNM Datasets")
        lines.append("https://data.bnm.gov.my/terms-of-use")
    body = "\n".join(lines)
    return [(f"<b>{escape(title)}</b>\n{escape(body)}", f"{title}\n{body}")]


def weekly_stats(snapshots, region, first, last):
    """Deduplicate by actual quotation date and source/type, not report date.

    Do not silently combine changed quote definitions. Only actual dates in the week count.
    """
    if region not in {"my", "cn"}:
        raise ValueError("gold_region_invalid")
    selected = {}
    definitions = set()
    for item in snapshots:
        row = item.get(region)
        if not row:
            continue
        stamp = date_value(row["date"])
        if not first <= stamp <= last:
            continue
        definitions.add((row["source"], row["quote_type"]))
        selected[stamp] = positive(row["price"])
    if not selected or len(definitions) != 1:
        return None
    prices = [selected[stamp] for stamp in sorted(selected)]
    return {"count": len(prices), "high": str(max(prices)), "low": str(min(prices)),
            "mean": str(sum(prices) / len(prices)), "latest": str(prices[-1]),
            "change": str(prices[-1] - prices[0]) if len(prices) >= 2 else None,
            "change_pct": str((prices[-1] - prices[0]) / prices[0] * 100) if len(prices) >= 2 else None}


# --- Malaysia gold in the Malaysia daily (D-018) ------------------------------------------
# Owner 2026-12-02: only the Malaysia daily shows gold; no China price and no comparison.

KIJANG_URL = "https://api.bnm.gov.my/public/kijang-emas"
BNM_USD_URL = "https://api.bnm.gov.my/public/exchange-rate/USD?session=1700&quote=rm"
# Same BNM 17:00 table, republished on the government open-data portal (already an approved host).
DATAGOV_USD_URL = ("https://api.data.gov.my/data-catalogue?id=exchangerates_daily_1700"
                   "&filter=middle@rate_type&sort=-date&limit=3")
TERMS_URL = "https://data.bnm.gov.my/terms-of-use"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "gold.yaml"
CONFIG_KEYS = {"enabled", "my_source", "fx_source", "fx_fallback", "china_source", "max_age_days"}
# Sanity bounds catch a changed unit or an inverted quote; they are far outside any recent price.
RM_PER_GRAM = (Decimal("100"), Decimal("3000"))
MYR_PER_USD = (Decimal("2.5"), Decimal("8"))
MAX_SPREAD = Decimal("0.10")


def load_gold_config(path=None):
    try:
        raw = yaml.safe_load(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))
        if (not isinstance(raw, dict) or set(raw) != CONFIG_KEYS or type(raw["enabled"]) is not bool
                or raw["china_source"] is not None or type(raw["max_age_days"]) is not int
                or not 1 <= raw["max_age_days"] <= 7):
            raise ValueError
        return raw
    except (OSError, UnicodeError, ValueError, TypeError, yaml.YAMLError):
        raise ValueError("invalid_gold_config") from None


def _json(body):
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (UnicodeError, ValueError, AttributeError):
        raise ValueError("gold_json") from None


def _within(value, bounds, code):
    if not bounds[0] <= value <= bounds[1]:
        raise ValueError(code)
    return value


def parse_kijang(body):
    """BNM /public/kijang-emas: the newest 1 oz buying and selling price."""
    payload = _json(body)
    data = payload.get("data") if isinstance(payload, dict) else None
    best = None
    for row in data if isinstance(data, list) else [data]:
        if not isinstance(row, dict) or not isinstance(row.get("one_oz"), dict):
            continue
        try:
            stamp = date_value(row.get("effective_date") or row.get("date"))
            buy, sell = positive(row["one_oz"].get("buying")), positive(row["one_oz"].get("selling"))
        except ValueError:
            continue
        if best is None or stamp > best[0]:
            best = (stamp, buy, sell)
    if best is None:
        raise ValueError("gold_schema")
    stamp, buy, sell = best
    if sell < buy or (sell - buy) / sell > MAX_SPREAD:
        raise ValueError("gold_spread")
    _within(kijang_mid(buy, sell), RM_PER_GRAM, "gold_range")
    return {"date": stamp.isoformat(), "buy": str(buy), "sell": str(sell)}


def _middle(rate):
    if rate.get("middle_rate") is not None:
        return positive(rate["middle_rate"])
    return (positive(rate.get("buying_rate")) + positive(rate.get("selling_rate"))) / 2


def parse_bnm_usd(body):
    """BNM /public/exchange-rate/USD?session=1700&quote=rm: ringgit per US dollar."""
    payload = _json(body)
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list):
        data = next((row for row in data if isinstance(row, dict) and row.get("currency_code") == "USD"), None)
    if not isinstance(data, dict) or data.get("currency_code", "USD") != "USD" or data.get("unit", 1) != 1:
        raise ValueError("fx_schema")
    rates = data.get("rate")
    best = None
    for rate in rates if isinstance(rates, list) else [rates]:
        if not isinstance(rate, dict):
            continue
        try:
            stamp, value = date_value(rate.get("date")), _middle(rate)
        except (ValueError, TypeError):
            continue
        if best is None or stamp > best[0]:
            best = (stamp, value)
    if best is None:
        raise ValueError("fx_schema")
    return {"date": best[0].isoformat(), "source": "BNM 17:00",
            "usd_myr": str(_within(best[1], MYR_PER_USD, "fx_range"))}


def parse_datagov_usd(body):
    """data.gov.my exchangerates_daily_1700 rows: the newest middle rate for USD."""
    rows = _json(body)
    best = None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("rate_type") != "middle":
            continue
        try:
            stamp = date_value(str(row.get("date", ""))[:10])
            value = positive(row.get("usd", row.get("USD")))
        except ValueError:
            continue
        if best is None or stamp > best[0]:
            best = (stamp, value)
    if best is None:
        raise ValueError("fx_schema")
    return {"date": best[0].isoformat(), "source": "BNM 17:00",
            "usd_myr": str(_within(best[1], MYR_PER_USD, "fx_range"))}


def _error_code(error):
    code = getattr(error, "code", None) or (error.args[0] if error.args else "")
    return code if isinstance(code, str) and len(code) <= 40 and code.isascii() else "gold_error"


def fetch_my_gold(now, *, load=None):
    """Read Kijang Emas and the USD rate once. Never raises: a failure leaves that part empty."""
    from .source_http import CONNECT_TIMEOUT, SourceError, SourceHttp

    result = {"version": 1, "fetched_at": now.isoformat(), "my": None, "fx": None, "errors": {}}
    client = None
    if load is None:
        client = httpx.Client(trust_env=False, follow_redirects=False,
                              timeout=httpx.Timeout(8.0, connect=CONNECT_TIMEOUT))
        load = SourceHttp(client).load
    try:
        try:
            result["my"] = parse_kijang(load(KIJANG_URL))
        except (SourceError, ValueError) as error:
            result["errors"]["kijang"] = _error_code(error)
        for name, url, parse in (("fx_bnm", BNM_USD_URL, parse_bnm_usd),
                                 ("fx_datagov", DATAGOV_USD_URL, parse_datagov_usd)):
            try:
                result["fx"] = parse(load(url))
                result["fx"]["via"] = name
                break
            except (SourceError, ValueError) as error:
                result["errors"][name] = _error_code(error)
    except Exception:
        result["errors"]["internal"] = "internal_error"
    finally:
        if client is not None:
            client.close()
    return result


def _age(day, stamp):
    return (day - date_value(stamp)).days


def my_gold_view(value, day, max_age=MAX_AGE_DAYS):
    """Numbers for the Malaysia daily, computed here and never by the AI."""
    if not isinstance(value, dict) or not isinstance(value.get("my"), dict):
        return {"state": "unavailable"}
    try:
        my = value["my"]
        age = _age(day, my["date"])
        if age < 0 or age > max_age:
            return {"state": "stale", "date": my["date"]}
        rm_g = kijang_mid(my["buy"], my["sell"])
        view = {"state": "ok", "date": my["date"], "rm_g": rm_g, "usd_g": None, "fx": None}
        fx = value.get("fx")
        try:
            if isinstance(fx, dict) and 0 <= _age(day, fx["date"]) <= max_age:
                rate = _within(positive(fx["usd_myr"]), MYR_PER_USD, "fx_range")
                view.update(usd_g=rm_g / rate, fx={"date": fx["date"], "usd_myr": rate})
        except (KeyError, TypeError, ValueError):
            pass  # A bad rate only drops the US$ figure.
        return view
    except (KeyError, TypeError, ValueError):
        return {"state": "unavailable"}


def _md(stamp):
    return f"{int(stamp[5:7])}/{int(stamp[8:10])}"


def my_gold_block(value, day, max_age=MAX_AGE_DAYS):
    """One (html, text) block for the Malaysia daily, or None when gold is switched off."""
    if value is None:
        return None
    view = my_gold_view(value, day, max_age)
    title = "🪙 金价"
    if view["state"] == "unavailable":
        body = "今天读不到 BNM 金价"
        return (f"<b>{escape(title)}</b> {escape(body)}", f"{title} {body}")
    if view["state"] == "stale":
        body = f"BNM 最近报价是 {_md(view['date'])}，已超过 {max_age} 天，暂不显示"
        return (f"<b>{escape(title)}</b> {escape(body)}", f"{title} {body}")
    price = f"每克 RM{view['rm_g']:,.2f}"
    if view["usd_g"] is not None:
        price += f" ≈ US${view['usd_g']:,.2f}"
    lines = [f"Kijang Emas 999.9 金币买卖中间价 · {_md(view['date'])} 报价"]
    if view["fx"]:
        lines.append(f"1 USD = RM{view['fx']['usd_myr']:.4f}（BNM 17:00 · {_md(view['fx']['date'])}）")
    else:
        lines.append("美元汇率暂缺，只显示令吉")
    source = "来源：Bank Negara Malaysia"
    html = (f"<b>{escape(title)} {escape(price)}</b>\n" + "\n".join(escape(line) for line in lines)
            + f"\n{escape(source)}（<a href=\"{TERMS_URL}\">数据条款</a>）")
    text = f"{title} {price}\n" + "\n".join(lines) + f"\n{source}（数据条款）"
    return (html, text)


def gold_probe_line(value, day):
    """A public live-check line: status codes and public prices only, never upstream text."""
    view = my_gold_view(value, day)
    errors = value.get("errors", {}) if isinstance(value, dict) else {}
    my = value.get("my") if isinstance(value, dict) else None
    fx = value.get("fx") if isinstance(value, dict) else None
    parts = [f"gold state={view['state']}"]
    if my:
        parts.append(f"kijang={my['date']} buy={my['buy']} sell={my['sell']}")
    if view.get("rm_g") is not None:
        parts.append(f"rm_g={view['rm_g']:.2f}")
    if fx:
        parts.append(f"fx={fx['via']} {fx['date']} usd_myr={fx['usd_myr']}")
    if view.get("usd_g") is not None:
        parts.append(f"usd_g={view['usd_g']:.2f}")
    parts.extend(f"{name}={code}" for name, code in sorted(errors.items()))
    return " ".join(parts)
