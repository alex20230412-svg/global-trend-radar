"""Turn the day's ranking snapshot into a short Chinese brief for the Owner's Telegram.

The detailed digest stays in the private archive. What the Owner reads is either an AI
summary written only from the day's items (titles, Trends context headlines, weather) or,
when no key is set or the model fails, a plain Chinese layout of the original titles.
"""

from dataclasses import dataclass, field
from datetime import timedelta, timezone
from html import escape
import json
import re
import time
import unicodedata

import httpx

from .delivery import split_parts
from .news import HOT_OUTLETS, group_stories, headline_pool, outlets_text, pushed_record, story_urls
from .layout import entry_key, quote_blocks, table_block, table_header, table_row, table_width
from .scoring import instant, trend_key
from .sources import _wiki_exclusions, clean_url


MYT = timezone(timedelta(hours=8), "MYT")
PROMPT_VERSION = "brief-v5.6"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
# Flash follows the format and the no-invention rule better than Flash-Lite (first live run).
GEMINI_MODELS = ("gemini-flash-latest", "gemini-flash-lite-latest")
# Visible ASCII only (no spaces or line breaks that could reach a header); Google key formats vary.
GEMINI_KEY = re.compile(r"[\x21-\x7e]{20,512}")
MAX_BRIEF_CHARS = 18000
COUNTRIES = {
    "MY": "马来西亚", "SG": "新加坡", "ID": "印尼", "TH": "泰国", "PH": "菲律宾", "VN": "越南",
    "US": "美国", "GB": "英国", "IN": "印度", "JP": "日本", "KR": "韩国", "TW": "台湾", "HK": "香港",
    "AU": "澳洲", "GLOBAL": "全球",
}
PUBLISHERS = {
    "malaysiakini": "当今大马", "malaysiakini_zh": "当今大马", "malay_mail": "Malay Mail",
    "fmt": "Free Malaysia Today", "bernama": "马新社 Bernama",
}
SOURCE_NAMES = {
    "malaysiakini": "当今大马（英文）", "malaysiakini_zh": "当今大马（中文）", "malay_mail": "Malay Mail",
    "fmt": "Free Malaysia Today", "bernama": "马新社", "hn": "Hacker News", "bluesky": "Bluesky",
    "mastodon_tags": "Mastodon 标签", "mastodon_links": "Mastodon 链接", "weather": "大马气象局",
    "gdelt": "GDELT", "apple_music_my": "Apple Music 榜", "app_store_my": "App Store 榜",
    "apple_music_cn": "Apple Music 中国榜", "app_store_cn": "App Store 中国榜",
    "baidu_teleplay": "百度电视剧榜", "baidu_movie": "百度电影榜", "baidu_novel": "百度小说榜",
    "wikipedia_my": "马来西亚维基百科", "weibo_archive": "微博存档", "chinanews_rss": "中新网", "baidu_hot": "百度热搜",
}
SYSTEM_PROMPT = """你为马来西亚华人编辑中文热点早报。只返回 JSON 对象 items 和 ideas。
items 的每行包含原样 id、label、why。label 是 8 个中文字以内的主题（例如「曲棍球队晋级」「公寓发生火灾」，太长会被截断），why 是一句简体中文原因。
优先保留马来西亚热搜，依照输入顺序。中国热议从候选选至多 8 条，维基从前 30 条选至多 5 条，排除色情或成人内容。
malaysia、other、china 的 label 必须是中文，概括发生了什么事；即使搜索词是英文、马来文或人名也要这样写，例如搜索词是人名时，写成「前部长撤回诉讼」「乐队吉他手逝世」这类事件描述，而不是照抄名字。可以用通行的中文译名，不要自创音译。
wiki 的 label 可以保留条目原名。歌曲名由程序显示原文。App（apps 和 cn_apps）的 label 写 2 到 5 个字的用途（例如 网购、电子钱包、直播带货），why 用一句话说明用途。不要重复同一人物、事件或作品。
标了 term_only 的行没有对得上的新闻：label 只写搜索词本身的中文意思（例如 fraud 写「诈骗」，cyber attack banks 写「银行遭网络攻击」，openai 写「OpenAI」，越南文或泰文的球赛写成「阿森纳对曼联」），why 写空字符串；不要猜它为什么热，也不要拿来当生意线索。
apps 和 cn_apps 的每一行都要给 label。只能依据输入的标题和上下文，不得加入条目里没有的事实。禁止编造数字、年龄、日期、人名。不知道原因就写「原因不明」。
不用写栏目、地区名单、搜索量、排名、链接或 Markdown，程序会补上。
ideas 最多 3 条，每条写成一个可以尝试的生意或服务：卖什么、做什么、给谁，并说明依据。不能只复述新闻或天气。
每条包含 text 和支持该推测的已有 ids。用保守语气，推测须有材料支持。"""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {name: {"type": "STRING"} for name in ("id", "label", "why")},
            "required": ["id", "label", "why"],
        }},
        "ideas": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"text": {"type": "STRING"}, "ids": {
                "type": "ARRAY", "items": {"type": "STRING"},
            }},
            "required": ["text", "ids"],
        }},
    },
    "required": ["items", "ideas"],
}


@dataclass
class Brief:
    parts: list[str]
    meta: dict = field(default_factory=dict)
    entries: list[dict] = field(default_factory=list)
    china_parts: list[str] = field(default_factory=list)
    # Multi-outlet stories this brief showed, so a daytime alert does not repeat them (D-019).
    stories: list[dict] = field(default_factory=list)


def _clean(value, limit=200):
    text = "".join(
        char for char in str(value or "")
        if unicodedata.category(char) not in {"Cf", "Cs", "Cc"} or char == "\n"
    )
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _countries(geos, exclude=None):
    return [COUNTRIES.get(geo, geo) for geo in geos or () if geo != exclude]


def _context(entry):
    context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
    return _clean(context.get("title"), 160), _clean(context.get("publisher"), 40), clean_url(context.get("url"))


def _link(entry):
    _title, _publisher, url = _context(entry)
    return url or clean_url(entry.get("url"))


def _date(now):
    local = instant(now).astimezone(MYT)
    return f"{local.month}月{local.day}日"


SPORTS = re.compile(r"\bvs?\.?\b|\bnba\b|\bnfl\b|\bepl\b|\bfc\b", re.IGNORECASE)
ADULT = re.compile(r"色情|成人视频|成人影片|性愛影片|性爱影片|\bporn(?:ography)?\b|\bhentai\b", re.IGNORECASE)
NUMBERS = re.compile(
    r"[0-9]+(?:[.,][0-9]+)*|"
    r"[〇零一二三四五六七八九十百千万两亿]+(?=\s*(?:岁|年|月|日|号|元|人|名|级|分钟|小时))"
)
LIMITS = {
    "malaysia": 8, "other": 4, "china": 8, "wiki": 5, "music": 5, "apps": 5,
    "news": 3, "weather": 3,
    "cn_tv": 5, "cn_movie": 3, "cn_novel": 3, "cn_music": 5, "cn_apps": 5,
}
HEADINGS = {
    "malaysia": "🔥 马来西亚热搜",
    "other": "🌏 全球热议",
    "china": "🇨🇳 中国热议",
    "wiki": "🔍 大家在查（维基）",
    "music": "🎵 大家在听",
    "apps": "📱 大家在下载",
}
# Owner 2026-11-27: China goes in a separate message, with what is popular there, not only news.
MAIN_SECTIONS = ("malaysia", "other", "wiki", "music", "apps")
CHINA_HEADINGS = {
    "china": "🔥 中国热议",
    "cn_tv": "📺 热门电视剧",
    "cn_movie": "🎬 热门电影",
    "cn_novel": "📚 热门小说",
    "cn_music": "🎵 中国热门歌曲",
    "cn_apps": "📱 中国热门 App",
}
CN_CHARTS = (
    ("cn_tv", "baidu_teleplay", "t"), ("cn_movie", "baidu_movie", "f"), ("cn_novel", "baidu_novel", "b"),
    ("cn_music", "apple_music_cn", "q"), ("cn_apps", "app_store_cn", "p"),
)
# Titles and descriptions there are already Chinese; only the apps need an AI purpose label.
NO_AI_SECTIONS = {"cn_tv", "cn_movie", "cn_novel", "cn_music"}
HOT_INDEX_SECTIONS = {"cn_tv", "cn_movie", "cn_novel"}
ARCHIVE_SECTIONS = {"other": "global"}
SHORT_LABELS = {"中新网": "中新"}
# Up to 12 characters; the table cuts anything past its width, the details show it in full.
LABEL_MAX_WIDTH = 24
HIDDEN_KEYS = {"link", "original_url", "also_searched_in", "countries", "volume", "views", "key", "query_only", "trends_query"}


WEATHER_ZH = (
    ("THUNDERSTORM", "雷暴警告"), ("CONTINUOUS RAIN", "持续降雨警告"), ("STRONG WIND", "强风和大浪警告"),
    ("TROPICAL", "热带气旋警告"), ("TSUNAMI", "海啸警告"), ("EARTHQUAKE", "地震消息"), ("HEAT", "热浪警告"),
)
WEATHER_LEVELS = (
    ("SEVERE", "严重"), ("DANGER", "危险"), ("ALERT", "戒备"),
    ("FIRST CATEGORY", "第一类"), ("SECOND CATEGORY", "第二类"), ("THIRD CATEGORY", "第三类"),
)


def _weather_zh(title):
    """Chinese name for a MET Malaysia warning when the AI gave none; unknown titles stay as they are."""
    upper = str(title).upper()
    for word, name in WEATHER_ZH:
        if word in upper:
            level = next((zh for key, zh in WEATHER_LEVELS if key in upper), "")
            return f"{name}（{level}）" if level else name
    return title


# A dash with spaces, a full-width bar or colon, ": ", or a dash between Chinese characters.
# "Wi-Fi Map" keeps its hyphen.
APP_TAGLINE = re.compile(r"\s+[-–—|｜]\s+|\s*[｜：]\s*|:\s+|(?<=[\u4e00-\u9fff])[-–—](?=[\u4e00-\u9fff])")


def _app_name(title):
    """Store names often carry a tagline: 「红果短剧 - 好内容多品类随心看」 -> (红果短剧, 好内容多品类随心看)."""
    parts = APP_TAGLINE.split(title, maxsplit=1)
    name = parts[0].strip()
    return (name or title), (parts[1].strip() if len(parts) > 1 else "")


def _is_sport(entry):
    return entry.get("category") == "体育" or SPORTS.search(str(entry.get("title", ""))) is not None


def _fingerprints(row):
    title = trend_key(row.get("term") or row.get("title") or "")
    headline = trend_key(row.get("headline") or "")
    return ({("title", name) for name in (title, headline) if name}
            | {("url", url) for url in (row.get("original_url"), row.get("link")) if url})


def _select_unique(rows, limit, seen):
    selected = []
    for row in rows:
        keys = _fingerprints(row)
        if not keys or seen & keys:
            continue
        selected.append(row)
        seen.update(keys)
        if len(selected) == limit:
            break
    return selected


def _wiki_excluded():
    try:
        return _wiki_exclusions()
    except Exception:
        return set()


def _numbered(rows, prefix):
    return [dict(row, id=f"{prefix}{number}") for number, row in enumerate(rows, 1)]


# Keep a source-owned query when the feed's suggested headline is not clearly about it.
# This is deliberately a conservative text check, not proof of what drove the searches.
_TREND_QUERY_NAMES = {"polis": "警察"}
_TREND_WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def _related_headline_matches(term, headline):
    query = trend_key(term)
    candidate = trend_key(headline)
    if re.fullmatch(r"[\u4e00-\u9fff]{3,}", query):
        return query in candidate
    words = {word for word in _TREND_WORDS.findall(query) if len(word) >= 3}
    found = words & set(_TREND_WORDS.findall(candidate))
    # One search word must appear whole in the headline; longer queries need two of their words.
    return bool(found) if len(words) == 1 else len(found) >= 2


def _trend_query_display(title):
    translated = _TREND_QUERY_NAMES.get(trend_key(title))
    return f"{translated}（{title}）" if translated else title


def _topics(entries, region_key, exclude=None):
    rows, sports = [], []
    for entry in entries:
        title = _clean(entry.get("title"), 100)
        if not title:
            continue
        headline, publisher, related_url = _context(entry)
        original = clean_url(entry.get("url"))
        is_trends = bool(original and original.startswith("https://trends.google.com/trends/explore?"))
        query_only = is_trends and not (related_url and _related_headline_matches(title, headline))
        if query_only:
            headline = publisher = ""
        link = original if query_only else related_url or original
        row = {
            "term": title, "headline": headline, "publisher": publisher,
            region_key: _countries(entry.get("geos"), exclude=exclude), "link": link,
            "original_url": original, "trends_query": is_trends, "query_only": query_only,
            "volume": _clean(entry.get("volume_raw"), 12) if exclude == "MY" else "",
            "key": entry_key(entry.get("title"), link),
        }
        (sports if _is_sport(entry) else rows).append(row)
    if sports:
        regions = list(dict.fromkeys(country for row in sports for country in row[region_key]))
        sport = {
            "term": "体育赛事", "headline": "；".join(row["term"] for row in sports[:4]),
            "publisher": "", region_key: regions[:6], "volume": "", "link": sports[0]["link"],
            "key": entry_key("体育赛事"),
        }
        limit = LIMITS["malaysia"] if exclude == "MY" else LIMITS["other"]
        rows.insert(min(len(rows), limit - 1), sport)
    return rows


def _candidate(entry):
    title = _clean(entry.get("title"), 120)
    url = clean_url(entry.get("url"))
    headline, publisher, _ = _context(entry)
    views = str(entry.get("views_ceil", ""))
    return {
        "title": title, "link": url, "headline": headline, "publisher": publisher,
        "source_label": _clean(entry.get("source_label") or entry.get("source_id"), 12),
        "views": int(views) if re.fullmatch(r"[0-9]{1,18}", views) else None,
        "key": entry_key(entry.get("title"), url),
    }


def collect_items(snapshot):
    """Prepare ranked, de-duplicated input with code-owned identifiers."""
    seen = set()
    items = {
        "malaysia": _numbered(_select_unique(
            _topics(snapshot.get("malaysia", []), "also_searched_in", exclude="MY"),
            LIMITS["malaysia"], seen,
        ), "m"),
    }
    other = [*snapshot.get("monitored_regions", []), *snapshot.get("rising", []), *snapshot.get("new", [])]
    items["other"] = _numbered(_select_unique(_topics(other, "countries"), LIMITS["other"], seen), "o")
    excluded = _wiki_excluded()
    for section, prefix in (("china", "c"), ("wiki", "k")):
        candidates = (_candidate(row) for row in snapshot.get(section, []))
        if section == "wiki":
            candidates = (row for row in candidates if row["title"].casefold() not in excluded)
        candidates = (row for row in candidates if row["title"] and row["link"]
                      and not (section == "wiki" and ADULT.search(row["title"])))
        items[section] = _numbered(_select_unique(candidates, 30, set(seen)), prefix)
    charts = snapshot.get("charts", {})
    for section, source_id, prefix in (("music", "apple_music_my", "s"), ("apps", "app_store_my", "a")):
        maker = "artist" if section == "music" else "developer"
        entries = ({
            "title": _clean(entry.get("title"), 100), maker: _clean(entry.get("artist"), 60),
            "genre": _clean(entry.get("genre"), 30), "link": clean_url(entry.get("url")),
            "key": entry_key(entry.get("title"), entry.get("url"), section=section, artist=entry.get("artist")),
        } for entry in charts.get(source_id, []))
        items[section] = _numbered(_select_unique(
            (row for row in entries if row["title"]), LIMITS[section], seen,
        ), prefix)
    china_seen = set()
    for section, source_id, prefix in CN_CHARTS:
        entries = ({
            "title": _clean(entry.get("title"), 100), "artist": _clean(entry.get("artist"), 60),
            "genre": _clean(entry.get("genre"), 30), "volume": _clean(entry.get("volume_raw"), 12),
            "link": clean_url(entry.get("url")),
            "key": entry_key(entry.get("title"), entry.get("url"), section=section, artist=entry.get("artist")),
        } for entry in charts.get(source_id, []))
        items[section] = _numbered(_select_unique(
            (row for row in entries if row["title"]), LIMITS[section], china_seen,
        ), prefix)
    news = ({
        "title": _clean(entry.get("title"), 160),
        "publisher": PUBLISHERS.get(entry.get("source_id"), _clean(entry.get("publisher"), 40)),
        "link": clean_url(entry.get("url")),
    } for entry in snapshot.get("local_news", []))
    items["news"] = _numbered(_select_unique((row for row in news if row["title"]), LIMITS["news"], seen), "n")
    latest = {}
    for entry in snapshot.get("weather", []):
        title = _clean(entry.get("title"), 120)
        until = instant(entry.get("valid_to"))
        if title and (title not in latest or (until and (latest[title][0] is None or until > latest[title][0]))):
            latest[title] = (until, clean_url(entry.get("url")))
    items["weather"] = _numbered([{
        "title": title, "until": until.astimezone(MYT).strftime("%m-%d %H:%M") if until else None, "link": url,
    } for title, (until, url) in list(latest.items())[:LIMITS["weather"]]], "w")
    return items


def _prompt_payload(items, now):
    payload = {"date": _date(now)}
    for section, rows in items.items():
        if section in NO_AI_SECTIONS:
            continue
        payload[section] = [{**{key: value for key, value in row.items()
                                if key not in HIDDEN_KEYS and value not in (None, "", [])},
                             **({"term_only": True} if row.get("query_only") else {})}
                            for row in rows]
    return json.dumps(payload, ensure_ascii=False)


def _source_name(source):
    if source.get("kind") == "trends":
        return f"Google 趋势（{COUNTRIES.get(source.get('geo'), source.get('geo'))}）"
    return SOURCE_NAMES.get(source.get("source_id"), _clean(source.get("source_id"), 40))


def _footer(snapshot):
    coverage = snapshot.get("coverage", [])
    active = [source for source in coverage if source.get("status") not in {"disabled", "unapproved"}]
    good = [source for source in active if source.get("status") in {"ok", "empty"}]
    problems = []
    for source in active:
        if source.get("status") in {"ok", "empty"}:
            continue
        if "weibo" in source.get("source_id", "") and (
            source.get("status") == "stale" or source.get("reason") in {"stale", "archive_stale"}
        ):
            problems.append("微博存档已停更")
        else:
            problems.append(_source_name(source))
    line = f"ℹ️ 数据来源 {len(good)}/{len(active)} 个正常"
    if problems:
        line += "；暂时没有数据：" + "、".join(problems[:6]) + ("等" if len(problems) > 6 else "")
    for source in good:
        day = source.get("data_day")
        if (source.get("source_id") == "wikipedia_my" and source.get("fallback")
                and isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
            line += f"\n维基百科采用 {day} 的马来西亚浏览榜"
            break
    return line


def sanitize(text):
    """Keep model text without model-supplied links, Markdown or controls."""
    text = re.sub(r"https?://\S+", "", str(text or ""))
    text = text.replace("**", "").replace("__", "").replace(chr(96), "")
    lines = []
    for line in text.splitlines():
        line = re.sub(r"^\s*#+\s*", "", line)
        line = "".join(char for char in line if unicodedata.category(char) not in {"Cc", "Cf", "Cs"})
        lines.append(" ".join(line.split()))
    cleaned = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


CN_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10_000, "亿": 100_000_000}


def _cn_number(token):
    """两 → 2, 二十三 → 23, 二〇二六 → 2026; anything else stays as written."""
    if not token or token[0] not in CN_DIGITS and token[0] not in CN_UNITS:
        return token
    if all(char in CN_DIGITS for char in token):
        return str(int("".join(str(CN_DIGITS[char]) for char in token)))
    total = section = 0
    digit = None
    for char in token:
        if char in CN_DIGITS:
            digit = CN_DIGITS[char]
        elif char in {"万", "亿"}:
            total += (section + (digit or 0)) * CN_UNITS[char]
            section, digit = 0, None
        else:
            section += (1 if digit is None else digit) * CN_UNITS[char]
            digit = None
    return str(total + section + (digit or 0))


# Small number words in English and Malay headlines, so "Three men" allows a translation's 三名.
WORD_NUMBERS = {word: str(value) for value, words in enumerate((
    (), ("one", "satu"), ("two", "dua"), ("three", "tiga"), ("four", "empat"), ("five", "lima"),
    ("six", "enam"), ("seven", "tujuh"), ("eight", "lapan"), ("nine", "sembilan"), ("ten", "sepuluh"),
    ("eleven",), ("twelve",),
)) for word in words}
WORD_PATTERN = re.compile(r"\b(" + "|".join(WORD_NUMBERS) + r")\b", re.IGNORECASE)


def numbers(text):
    """Numbers a text states; numerals and small number words count as their value (两名 = 2 = two)."""
    text = unicodedata.normalize("NFKC", text)
    found = {_cn_number(token) for token in NUMBERS.findall(text)}
    return found | {WORD_NUMBERS[word.casefold()] for word in WORD_PATTERN.findall(text)}


def _has_chinese(text):
    return any("\u4e00" <= char <= "\u9fff" for char in text or "")


def _reference(row):
    return " ".join(str(row.get(name) or "") for name in (
        "term", "title", "headline", "publisher", "artist", "developer", "genre",
    ))


def _model_json(text, items):
    if not isinstance(text, str) or len(text) > MAX_BRIEF_CHARS:
        raise ValueError("invalid_output")
    raw = json.loads(text)
    if (not isinstance(raw, dict) or not isinstance(raw.get("items"), list)
            or not isinstance(raw.get("ideas"), list)):
        raise ValueError("invalid_output")
    by_id = {row["id"]: row for rows in items.values() for row in rows}
    annotations = {}
    for proposed in raw["items"]:
        if not isinstance(proposed, dict):
            continue
        key, label, why = (proposed.get(name) for name in ("id", "label", "why"))
        if not isinstance(key, str) or key not in by_id or key in annotations:
            continue
        if not isinstance(label, str) or not isinstance(why, str):
            continue
        label, why = _clean(sanitize(label)), _clean(sanitize(why), MAX_BRIEF_CHARS)
        reference = numbers(_reference(by_id[key]))
        # Check the label and the reason separately: an invented number in one drops only that part,
        # and the source title or headline is shown in its place.
        label_ok = bool(label) and table_width(label) <= LABEL_MAX_WIDTH and not numbers(label) - reference
        why_ok = bool(why) and not numbers(why) - reference
        annotations[key] = (label if label_ok else "", _clean(why, 42) if why_ok else "")
    # 12/19 and 12/20 went fully untranslated because no Malaysia row had a label; only an answer
    # with no usable label at all is refused now.
    topical = {row["id"] for section, rows in items.items() if section not in {"weather", "news"} for row in rows}
    if not any(label for key, (label, _why) in annotations.items() if key in topical):
        raise ValueError("no_labels")
    return annotations, raw["ideas"]


def _ideas(proposals, rows):
    usable = {row["id"]: row for row in rows if not row.get("query_only")}
    lines = []
    for proposal in proposals:
        if not isinstance(proposal, dict):
            continue
        text, ids = proposal.get("text"), proposal.get("ids")
        if (not isinstance(text, str) or not isinstance(ids, list) or not ids
                or any(not isinstance(key, str) or key not in usable for key in ids)):
            continue
        text = _clean(sanitize(text), 80)
        references = " ".join(_reference(usable[key]) for key in ids)
        if text and text not in lines and numbers(text) <= numbers(references):
            lines.append(text)
        if len(lines) == 3:
            break
    return lines


def _section_rows(items, annotations, sections=MAIN_SECTIONS):
    seen = set()
    for section in sections:
        rows = items[section]
        if annotations is not None and section in {"china", "wiki"}:
            rows = [row for row in rows if row["id"] in annotations]
        yield section, _select_unique(rows, LIMITS[section], seen)


def _heading(now):
    local = instant(now).astimezone(MYT)
    weekday = "一二三四五六日"[local.weekday()]
    return f"📅 {_date(now)}（周{weekday}）热点早报"


def _table_view(section, row):
    if row.get("outlets"):
        return f"{row['outlets']}家"
    if section == "malaysia":
        volume = row.get("volume", "")
        return volume if re.fullmatch(r"[0-9,.]+[KkMmBb]?\+?", volume) else "-"
    if section == "wiki":
        views = row["views"]
        return "-" if views is None else f"{views // 1000}K" if views >= 1000 else str(views)
    if section in HOT_INDEX_SECTIONS:
        volume = row.get("volume", "")
        if not re.fullmatch(r"[0-9]{1,12}", volume):
            return "-"
        value = int(volume)
        return f"{value / 1_000_000:.1f}M" if value >= 1_000_000 else f"{value // 1000}K" if value >= 1000 else str(value)
    return None


def _format_brief(items, snapshot, now, previous_keys, token_notice, annotations=None, ideas=(), gold_block=None):
    heading = _heading(now)
    opening = heading if annotations is not None else heading + "\n（AI 摘要今天不可用，点开看原文）"
    blocks = [(f"<b>{escape(heading)}</b>" + escape(opening[len(heading):]), opening)]
    tables, details, history, shown = _render_sections(
        items, annotations, previous_keys, MAIN_SECTIONS, HEADINGS)
    if tables:
        blocks.append(table_block(tables))
    blocks.extend(quote_blocks("为什么热（点开看）", details))
    return _finish_main(blocks, items, snapshot, history, shown, token_notice, annotations, ideas, gold_block)


def _render_sections(items, annotations, previous_keys, sections, headings):
    tables, details, history, shown = [], [], [], []
    labels_seen = set()
    for section, rows in _section_rows(items, annotations, sections):
        if not rows:
            continue
        metric_width = (max(6, *(table_width(_table_view(section, row)) for row in rows))
                        if section == "malaysia" else 5 if section in HOT_INDEX_SECTIONS else 7)
        section_header = (table_header("搜索量", metric_width=metric_width) if section == "malaysia" else
                          table_header("浏览", "条目") if section == "wiki" else
                          table_header("热度", "名称") if section in HOT_INDEX_SECTIONS else
                          table_header(title="名称 · 用途") if section == "cn_apps" else
                          table_header(title="用途", app=True) if section == "apps" else table_header())
        table = []
        for number, row in enumerate(rows, 1):
            title = row.get("term") or row["title"]
            label, why = (annotations or {}).get(row["id"], ("", ""))
            if row.get("query_only"):
                why = ""  # only the term's Chinese meaning; no guessed reason (D-021)
            query_title = _trend_query_display(title) if row.get("trends_query") else title
            if label and trend_key(label) in labels_seen:
                label = ""
            labels_seen.add(trend_key(label or title))
            shown_title = label or query_title
            if section == "apps":
                # The developer's company name is not a use; show a dash rather than confuse.
                shown_title = label or why or row.get("genre") or "—"
            elif section in {"music", "cn_music"}:
                # Song names stay original in the table; the AI's note goes in the details.
                shown_title = f"{title} — {row['artist']}" if row.get("artist") else title
            elif section == "cn_apps":
                # Chinese app names would not survive the ASCII name column.
                name, tagline = _app_name(title)
                shown_title = f"{name} · {label or tagline or row.get('genre') or '用途不明'}"
            elif section in HOT_INDEX_SECTIONS:
                shown_title = title
            table.append(table_row(
                number, _table_view(section, row), shown_title, metric_width=metric_width,
                marker="📰" if row.get("outlets") else previous_keys is not None and row["key"] not in previous_keys,
                app_name=_app_name(title)[0] if section == "apps" else None,
                suffix=f"（{SHORT_LABELS.get(row['source_label'], row['source_label'])}）" if section == "china" else "",
            ))
            fallback = row.get("headline") or ""
            if annotations is not None and section in {"malaysia", "other"} and not _has_chinese(fallback):
                fallback = ""  # an untranslated headline is not shown as the reason; 🔗 still opens it
            explanation = why or fallback or row.get("artist") or row.get("genre") or ""
            regions = row.get("also_searched_in") or row.get("countries") or ()
            details.append((
                f"{'📰' if row.get('outlets') else headings[section].split()[0]} {number}. "
                f"{title if section in {'music', 'apps', 'cn_music', 'cn_apps', *HOT_INDEX_SECTIONS} else label or query_title}"
                + (f"（搜索词：{title}）" if row.get("trends_query") and label and label != title else "")
                + (f" · {explanation}" if explanation else "")
                + (f"（{'、'.join(regions)}{'也在搜' if section == 'malaysia' else ''}）" if regions else ""),
                row["link"],
            ))
            history.append({
                "key": row["key"], "section": ARCHIVE_SECTIONS.get(section, section),
                "title": title, "url": row["link"], "metric": row.get("views") if section == "wiki" else row.get("volume"),
                "source": row.get("source_label"), "artist": row.get("artist"),
                "label": label, "why": why, "context": row.get("headline") or "",
            })
        tables.append((headings[section], section_header, table))
        shown.extend(rows)
    return tables, details, history, shown


def _finish_main(blocks, items, snapshot, history, shown, token_notice, annotations, ideas, gold_block=None):
    news = []
    used = {key for row in shown for key in _fingerprints(row)}
    final_news = _select_unique(items["news"], LIMITS["news"], used)
    for row in final_news + items["weather"]:
        label, why = (annotations or {}).get(row["id"], ("", ""))
        suffix = f"，到 {row['until']}" if row.get("until") else ""
        if row.get("publisher"):
            suffix += f"（{row['publisher']}）"
        text = why or label or (_weather_zh(row["title"]) if row["id"].startswith("w") else row["title"])
        news.append(((text.rstrip("。.") if suffix else text) + suffix, row.get("link")))
    if not items["weather"]:
        weather_unavailable = any(source.get("kind") == "weather" and source.get("status") not in {"ok", "empty"}
                                  for source in snapshot.get("coverage", []))
        news.append(("天气数据暂不可用" if weather_unavailable else "今天没有天气警告", None))
    if gold_block is not None:
        # Fixed figures from BNM, computed in code (D-018); the AI never sees or writes them.
        blocks.append(gold_block)
    blocks.extend(quote_blocks("新闻和天气（点开看）", news))
    shown.extend(final_news + items["weather"])
    # Ideas may cite China rows too, although those appear in the separate message.
    tips = _ideas(ideas, shown + items.get("china", []))
    if tips:
        name = "💡 可能的生意线索（AI 推测，仅供参考）"
        body = "\n".join(f"• {tip}" for tip in tips)
        blocks.append((f"<b>{escape(name)}</b>\n{escape(body)}", f"{name}\n{body}"))

    footer = _footer(snapshot)
    if annotations is not None:
        footer += "\n以上由 AI 根据当天标题整理，可能有误，点 🔗 看原文"
    if token_notice:
        footer += f"\n{token_notice}"
    blocks.append((escape(footer, quote=False), footer))
    return blocks, history


def _format_china(items, now, previous_keys, annotations=None):
    tables, details, history, _shown = _render_sections(
        items, annotations, previous_keys, tuple(CHINA_HEADINGS), CHINA_HEADINGS)
    if not tables:
        return [], history
    local = instant(now).astimezone(MYT)
    heading = f"🇨🇳 中国在流行 · {_date(now)}（周{'一二三四五六日'[local.weekday()]}）"
    blocks = [(f"<b>{escape(heading)}</b>", heading), table_block(tables)]
    blocks.extend(quote_blocks("原因和详情（点开看）", details))
    footer = "数据来自微博热搜存档、百度热搜和热门榜、Apple 中国区榜单"
    if annotations is not None:
        footer += "\n热议标签由 AI 整理，可能有误，点 🔗 看原文"
    blocks.append((escape(footer, quote=False), footer))
    return blocks, history


def _with_stories(items, stories):
    """Put multi-outlet stories into the Malaysia list and order the news list by outlet count.

    Returns the items to render and the stories shown, for the daytime alert's repeat check.
    """
    if not stories:
        return items, []
    taken = {url for row in items["malaysia"] for url in (row.get("link"), row.get("original_url")) if url}
    names = {trend_key(row.get("term") or row.get("title") or "") for row in items["malaysia"]}
    hot, folded, shown = [], [], []
    for story in stories:
        if story_urls(story) & taken or trend_key(story["label"]) in names:
            continue  # a Google trend row already carries this story
        newest = story["headlines"][0]
        if story["count"] >= HOT_OUTLETS and len(hot) < 3:
            hot.append({
                "id": f"s{len(hot) + 1}", "term": story["label"], "title": story["label"], "volume": "",
                "outlets": story["count"],
                "headline": f"{story['why']}（{outlets_text(story)}）" if story["why"] else outlets_text(story),
                "link": clean_url(newest["url"]), "key": entry_key(story["label"]),
            })
            shown.append(story)
        elif len(folded) < LIMITS["news"]:
            text = f"{story['label']}：{story['why']}" if story["why"] else story["label"]
            folded.append({"id": f"sn{len(folded) + 1}", "title": text, "publisher": f"{story['count']} 家在报",
                           "link": clean_url(newest["url"])})
            shown.append(story)
    covered = set().union(*(story_urls(story) for story in shown)) if shown else set()
    rest = [row for row in items["news"] if row.get("link") not in covered]
    rendered = dict(items)
    rendered["malaysia"] = hot + items["malaysia"]
    rendered["news"] = folded + rest
    return rendered, shown


def _stories(snapshot, now, writer):
    pool = headline_pool(snapshot, now)
    if not pool:
        return [], "no_headlines"
    return group_stories(pool, writer)


def build_brief(snapshot, now, report_id, writer=None, *, previous_keys=None, token_notice=None, gold_block=None):
    """Build a Telegram brief from source rows and optional validated annotations."""
    items = collect_items(snapshot)
    meta = {"prompt_version": PROMPT_VERSION, "mode": "plain", "status": "no_writer", "model": None}
    text = None
    if writer is not None:
        try:
            text, status, model = writer.write(SYSTEM_PROMPT, _prompt_payload(items, now))
            meta.update(status=status, model=model)
        except Exception:
            text, meta["status"] = None, "invalid_output"
    # A separate small call groups headlines; its failure leaves the brief as it was (D-019).
    stories, meta["news_status"] = _stories(snapshot, now, writer)
    main_items, shown_stories = _with_stories(items, stories)
    records = [pushed_record(story) for story in shown_stories]
    if text is not None:
        try:
            annotations, ideas = _model_json(text, items)
            blocks, entries = _format_brief(
                main_items, snapshot, now, previous_keys, token_notice, annotations, ideas, gold_block,
            )
            china, china_entries = _format_china(items, now, previous_keys, annotations)
            parts = split_parts(blocks, label=report_id)
            china_parts = split_parts(china, label=f"{report_id}-china") if china else []
            meta.update(mode="ai", status="ok")
            return Brief(parts, meta, entries + china_entries, china_parts, records)
        except Exception:
            meta["status"] = "invalid_output"
    blocks, entries = _format_brief(main_items, snapshot, now, previous_keys, token_notice, gold_block=gold_block)
    china, china_entries = _format_china(items, now, previous_keys)
    china_parts = split_parts(china, label=f"{report_id}-china") if china else []
    return Brief(split_parts(blocks, label=report_id), meta, entries + china_entries, china_parts, records)


TRANSIENT = {"http_429", "http_500", "http_502", "http_503", "http_504"}


class UnavailableWriter:
    """Stands in for the model when no usable key is configured, so the archive says why."""

    def __init__(self, reason):
        self.reason = reason

    def write(self, system, prompt, schema=None):
        return None, self.reason, None


class GeminiWriter:
    """Minimal Gemini generateContent client. Errors are reported as fixed status codes only."""

    def __init__(self, key, *, transport=None, models=GEMINI_MODELS, timeout=90.0,
                 retry_delay=30.0, sleep=time.sleep):
        key = key.strip() if isinstance(key, str) else key
        if not isinstance(key, str) or not GEMINI_KEY.fullmatch(key):
            raise ValueError("invalid_gemini_key")
        self._key = key
        self._transport = transport
        self._models = tuple(models)
        self._timeout = timeout
        self._retry_delay = retry_delay
        self._sleep = sleep

    def _client(self):
        return httpx.Client(transport=self._transport, timeout=httpx.Timeout(self._timeout, connect=10.0),
                            trust_env=False, follow_redirects=False)

    def _headers(self):
        return {"x-goog-api-key": self._key, "Content-Type": "application/json"}

    def _discover(self, client):
        try:
            response = client.get(f"{GEMINI_BASE}/models", params={"pageSize": 200}, headers=self._headers())
            if response.status_code != 200:
                return []
            models = response.json().get("models", [])
        except (httpx.HTTPError, ValueError, AttributeError):
            return []
        names = []
        for model in models if isinstance(models, list) else []:
            if not isinstance(model, dict) or "generateContent" not in (model.get("supportedGenerationMethods") or []):
                continue
            name = str(model.get("name", "")).removeprefix("models/")
            if not re.fullmatch(r"gemini-[a-z0-9.-]{1,60}", name) or "flash" not in name:
                continue
            if any(word in name for word in ("tts", "live", "image", "audio", "embedding", "transcribe",
                                              "robotics", "omni", "exp")):
                continue
            names.append(name)
        stable = [name for name in names if "preview" not in name]
        ordered = sorted(stable or names, key=lambda name: ("lite" not in name, [-ord(c) for c in name]))
        return ordered[:3]

    def _generate(self, client, model, system, prompt, schema=None):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2, "maxOutputTokens": 8192,
                "responseMimeType": "application/json", "responseSchema": schema or RESPONSE_SCHEMA,
            },
        }
        response = client.post(f"{GEMINI_BASE}/models/{model}:generateContent", json=body, headers=self._headers())
        if response.status_code != 200:
            return None, f"http_{response.status_code}"
        try:
            candidates = response.json().get("candidates") or []
            parts = candidates[0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts if isinstance(part, dict) and not part.get("thought"))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return None, "invalid_response"
        return (text, "ok") if text.strip() else (None, "empty_output")

    def write(self, system, prompt, schema=None):
        """One more pass after a short wait when every model was busy (a live preview saw 503)."""
        text, status, model = self._write_once(system, prompt, schema)
        if text is None and self._retry_delay and (status in TRANSIENT or status.startswith("network_")):
            self._sleep(self._retry_delay)
            text, status, model = self._write_once(system, prompt, schema)
        return text, status, model

    def _write_once(self, system, prompt, schema=None):
        """Try each model in turn; a timeout or error on one falls through to the next."""
        status, last, tried, missing = "no_model", None, [], False
        try:
            with self._client() as client:
                queue = list(self._models)
                while queue:
                    model = queue.pop(0)
                    if model in tried:
                        continue
                    tried.append(model)
                    try:
                        text, status = self._generate(client, model, system, prompt, schema)
                    except httpx.HTTPError as error:
                        text, status = None, f"network_{type(error).__name__}"[:48]
                    last = model
                    if text is not None:
                        return text, status, model
                    if status in {"http_401", "http_403"}:
                        return None, status, model  # the key itself is refused; other models will be too
                    missing = missing or status in {"http_404", "http_400"}
                    if not queue and missing:
                        missing = False
                        queue = [name for name in self._discover(client) if name not in tried]
        except httpx.HTTPError as error:
            return None, f"network_{type(error).__name__}"[:48], last
        return None, status, last
