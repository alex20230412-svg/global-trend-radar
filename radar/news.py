"""Stories that several Malaysian outlets report at once (D-019).

Gemini only groups headlines that describe the same event, across English, Malay and Chinese.
Code checks every id, counts distinct publishers from our own records and refuses numbers the
headlines do not contain, so the AI cannot invent a story or inflate its coverage.
"""
from datetime import timedelta
from html import escape
import json
import time

from .layout import quote_blocks
from .scoring import NEWS_PER_OUTLET, instant, trend_key

# Display names; Malaysiakini English and Chinese count as one publisher.
OUTLETS = {"malaysiakini": "当今大马", "malay mail": "马来邮报", "free malaysia today": "FMT", "bernama": "马新社"}
HOT_OUTLETS = 3      # shown as 📰 rows in 🔥 马来西亚热搜
ALERT_OUTLETS = 3    # daytime alert, Owner 2026-12-12
POOL_HOURS = 24
PER_OUTLET = NEWS_PER_OUTLET  # same cap as the upstream balanced snapshot
RETRY_DELAY = 45     # one more try when Gemini is busy (12/4 08:40: both models answered 503)
TRANSIENT = ("http_429", "http_500", "http_502", "http_503", "http_504", "network_")
MAX_STORIES = 8
NEWS_SCHEMA = {
    "type": "OBJECT",
    "properties": {"stories": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {"ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                       "label": {"type": "STRING"}, "why": {"type": "STRING"},
                       "titles": {"type": "ARRAY", "items": {
                           "type": "OBJECT",
                           "properties": {"id": {"type": "STRING"}, "zh": {"type": "STRING"}},
                           "required": ["id", "zh"],
                       }}},
        "required": ["ids", "label", "why"],
    }}},
    "required": ["stories"],
}
NEWS_SYSTEM = """你会收到马来西亚几家媒体最近的新闻标题（英文、马来文、中文混合），每条有 id 和 outlet。
把报道同一件具体事件的标题放进同一组：同一宗案件、同一项宣布、同一场事故，以及它的后续进展。
只是同一大主题（例如都和教育有关）但不是同一事件的，不要合并。每条标题最多属于一组。
每组至少要有两个不同的 outlet，最多 8 组，报道的 outlet 越多排越前。
label：中文事件名，不超过 12 个字。why：一句中文说明发生了什么，不超过 40 个字。
titles：组内每条标题的简短中文翻译，用 id 对应，忠实原意，不加内容；原本是中文的照抄。
label、why 和 titles 只能根据这些标题，不能加入标题里没有的数字、人名或细节。只输出 JSON。"""


def headline_pool(snapshot, now, hours=POOL_HOURS):
    """The snapshot's current Malaysian headlines published in the last day."""
    since = instant(now) - timedelta(hours=hours)
    pool, per_outlet = [], {}
    for row in snapshot.get("news_pool") or []:
        try:
            when = instant(row["published_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if when is None or when < since or not (row.get("title") and row.get("url") and row.get("publisher")):
            continue
        per_outlet[row["publisher"]] = per_outlet.get(row["publisher"], 0) + 1
        if per_outlet[row["publisher"]] <= PER_OUTLET:  # the pool is newest first
            pool.append(row)
    return pool


def group_stories(pool, writer, *, minimum=2, limit=MAX_STORIES, sleep=time.sleep, retry_delay=RETRY_DELAY):
    """Return (stories, status). Never raises; a failure means no stories, never a guessed one."""
    from .brief import numbers, sanitize

    if writer is None:
        return [], "no_writer"
    if len({row["publisher"] for row in pool}) < minimum:
        return [], "too_few_outlets"
    rows = {f"h{number}": row for number, row in enumerate(pool, 1)}
    data = [{"id": ident, "outlet": OUTLETS.get(row["publisher"], row["publisher"]),
             "title": str(row["title"])[:200]} for ident, row in rows.items()]
    prompt = json.dumps(data, ensure_ascii=False)
    try:
        text, status, _ = writer.write(NEWS_SYSTEM, prompt, schema=NEWS_SCHEMA)
        if text is None and retry_delay and str(status).startswith(TRANSIENT):
            sleep(retry_delay)
            text, status, _ = writer.write(NEWS_SYSTEM, prompt, schema=NEWS_SCHEMA)
            status = f"{status}_retried" if text is None else status
    except Exception as error:
        return [], f"error_{type(error).__name__}"[:48]
    if text is None:
        return [], status or "no_output"
    try:
        output = json.loads(text)
        raw = output.get("stories") if isinstance(output, dict) else None
        if not isinstance(raw, list):
            return [], "invalid_output"
    except (TypeError, ValueError):
        return [], "invalid_output"
    used, stories = set(), []
    for story in raw[:20]:
        if not isinstance(story, dict) or not isinstance(story.get("ids"), list):
            continue
        ids = [ident for ident in dict.fromkeys(story["ids"]) if isinstance(ident, str) and ident in rows]
        ids = [ident for ident in ids if ident not in used]
        heads = [rows[ident] for ident in ids]
        publishers = sorted({row["publisher"] for row in heads})
        if len(publishers) < minimum:
            continue
        reference = " ".join(row["title"] for row in heads)
        label = sanitize(story.get("label") if isinstance(story.get("label"), str) else "")[:16]
        why = sanitize(story.get("why") if isinstance(story.get("why"), str) else "")[:60]
        if not label or numbers(label) - numbers(reference):
            continue
        if numbers(why) - numbers(reference):
            why = ""
        used.update(ids)
        chinese = {}
        for item in story.get("titles") if isinstance(story.get("titles"), list) else []:
            if not isinstance(item, dict) or item.get("id") not in ids or not isinstance(item.get("zh"), str):
                continue
            zh = sanitize(item["zh"])[:80]
            if zh and not numbers(zh) - numbers(rows[item["id"]]["title"]):
                chinese.setdefault(item["id"], zh)
        heads = sorted(((ident, rows[ident]) for ident in ids), key=lambda pair: pair[1]["published_at"],
                       reverse=True)
        stories.append({
            "label": label, "why": why, "count": len(publishers),
            "outlets": [OUTLETS.get(name, name) for name in publishers],
            "headlines": [{**{key: row.get(key) for key in ("title", "url", "publisher", "published_at")},
                           "zh": chinese.get(ident, "")} for ident, row in heads],
        })
    stories.sort(key=lambda story: story["headlines"][0]["published_at"], reverse=True)
    stories.sort(key=lambda story: -story["count"])  # stable: most outlets first, then newest
    return stories[:limit], "ok"


def story_urls(story):
    return {head["url"] for head in story["headlines"]}


def outlets_text(story):
    return f"{story['count']} 家在报：{'、'.join(story['outlets'])}"


def already_pushed(story, pushed):
    """A story counts as pushed when it shares a headline or its name with one sent today."""
    urls, name = story_urls(story), trend_key(story["label"])
    return any(urls & set(old.get("urls", ())) or name == old.get("key") for old in pushed)


def pushed_record(story):
    return {"key": trend_key(story["label"]), "label": story["label"], "count": story["count"],
            "urls": sorted(story_urls(story))}


def _links(story, limit=3):
    """One headline per outlet first, so the alert shows who is reporting."""
    first = {}
    for link in story["headlines"]:
        first.setdefault(link["publisher"], link)
    rest = [link for link in story["headlines"] if link not in first.values()]
    return (list(first.values()) + rest)[:limit]


def alert_blocks(stories, local):
    """Telegram blocks for a daytime alert, in the daily's style: Chinese first, links folded."""
    title = f"📰 多家媒体在报 · {local.month}/{local.day} {local:%H:%M}"
    blocks = [(f"<b>{escape(title)}</b>", title)]
    for story in stories:
        head = f"{story['label']}（{story['count']} 家）"
        lines = ([story["why"]] if story["why"] else []) + [" · ".join(story["outlets"])]
        blocks.append((f"<b>{escape(head)}</b>" + "".join(f"\n{escape(line)}" for line in lines),
                       head + "".join(f"\n{line}" for line in lines)))
        rows = [(f"{link.get('zh') or link['title']}（{OUTLETS.get(link['publisher'], link['publisher'])}）",
                 link["url"]) for link in _links(story)]
        blocks.extend(quote_blocks("相关报道（点开看）", rows))
    note = "AI 归类和翻译，可能有误"
    blocks.append((escape(note), note))
    return blocks
