"""Offline gold comparison primitives. No provider calls until source clearance.

All values are Decimal, and snapshots are JSON-compatible. No model involvement.
"""
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from html import escape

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
