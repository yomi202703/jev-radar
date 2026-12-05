"""Publisher feeds for news, practice case studies and UI/UX writing."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone

from ..paths import CONFIG
from ..store import Item
from .base import Source, get_text

# A feed can carry months of posts. The digest window cuts again later, so
# this only keeps a first run from handing Jev a quarter's back catalogue.
RECENT_DAYS = 10


def _roster(source: str) -> list[dict]:
    with open(CONFIG / "feeds.json", encoding="utf-8") as f:
        return [e for e in json.load(f) if e["source"] == source]


def _time(e) -> datetime | None:
    st = e.get("published_parsed") or e.get("updated_parsed")
    return datetime(*st[:6], tzinfo=timezone.utc) if st else None


def _fetch(source: str) -> list[Item]:
    import feedparser
    since = datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)
    out: list[Item] = []
    for f in _roster(source):
        if f.get("post_prefix"):
            out.extend(_index(source, f, since))
            continue
        try:
            # Plain User-Agent, as with the Information's feed: these answer an
            # honest client, so there is nothing to borrow.
            # InfoQ answers 406 to the feed media types and serves the same
            # feed to "application/xml", so a roster entry may name its own.
            text = get_text(f["url"], accept=f.get("accept", "application/rss+xml, application/atom+xml"),
                            headers={"User-Agent": "jev-radar/1.0"})
        except Exception as exc:
            print(f"  {source} {f['name']}: {str(exc)[:80]}")
            continue
        # An HTML page where a feed should be is a bot check or a moved feed.
        # Said out loud and skipped - never worked around.
        if text.lstrip()[:15].lower().startswith(("<!doctype html", "<html")):
            print(f"  {source} {f['name']}: HTML が返った（確認画面かフィード移動）。読まない。")
            continue
        feed = feedparser.parse(text)
        kept = 0
        for e in feed.entries:
            t = _time(e)
            # Undated entries are dropped, as org_blogs does: an item with no
            # place on a timeline cannot be judged recent.
            if t is None or t < since or not e.get("link"):
                continue
            url = e.link.split("?")[0]
            body = html.unescape(re.sub(r"<[^>]+>", " ", e.get("summary", "")))
            out.append(Item(
                source=source, source_id=url, url=url,
                title=html.unescape(e.get("title") or "")[:300],
                author=e.get("author"),
                body=re.sub(r"\s+", " ", body).strip() or None,
                # Feeds are English unless the roster says otherwise (the
                # Japanese design blogs added 2026-09-29 carry "lang": "ja").
                lang=f.get("lang", "en"),
                posted_at=t.isoformat(),
                metrics={"venue": f["name"]},
            ))
            kept += 1
        print(f"  {source} {f['name']}: {kept}/{len(feed.entries)} recent")
    return out


def _index(source: str, f: dict, since: datetime) -> list[Item]:
    """A blog with no feed, read from its index page by the company-blog reader.

    Added 2026-09-29 for companies whose posts are worth having and who publish
    no feed (Notion, Wayfair, Microsoft Design): `org_blogs` already finds post
    links under `post_prefix` and dates each post from its own page, so this only
    files what it returns under this source and venue. Honest client throughout;
    a site that refuses it stays unread.
    """
    from dataclasses import replace
    from . import org_blogs
    try:
        items = org_blogs._one({**f, "org": f["name"]}, since)
    except Exception as exc:
        print(f"  {source} {f['name']}: {str(exc)[:80]}")
        return []
    print(f"  {source} {f['name']}: {len(items)} recent (index)")
    return [replace(i, source=source, author=None, lang=f.get("lang", "en"),
                    metrics={"venue": f["name"]}) for i in items]


def fetch_ux_blogs() -> list[Item]:
    return _fetch("ux_blogs")


def fetch_news() -> list[Item]:
    return _fetch("news")


# The one case collection that already filters for depth, read from its Hugging
# Face copy: the web listing is drawn by JavaScript, and its RSS dates are not
# when a case was added (944 rows dated 2026 there against 757 by `created_at`,
# counted 2026-09-29), while the dataset carries the company, the industry and
# the original talk or post. Newest rows come first.
ZENML_ROWS = ("https://datasets-server.huggingface.co/rows?dataset=zenml/llmops-database"
              "&config=default&split=train&offset={offset}&length=100")
ZENML_VENUE = "ZenML LLMOps Database"


def _zenml() -> list[Item]:
    from .base import get_json
    since = datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)
    out: list[Item] = []
    # Rows arrive in batches of up to ~150 on one day; three pages cover that.
    for offset in (0, 100, 200):
        try:
            rows = get_json(ZENML_ROWS.format(offset=offset),
                            headers={"User-Agent": "jev-radar/1.0"})["rows"]
        except Exception as exc:
            print(f"  cases {ZENML_VENUE}: {str(exc)[:80]}")
            break
        fresh = 0
        for r in (x["row"] for x in rows):
            try:
                t = datetime.fromisoformat((r.get("created_at") or "").replace("Z", "+00:00"))
            except ValueError:
                continue
            if t < since:
                continue
            fresh += 1
            # The original talk or post is the URL, so an AWS post read from
            # its own feed and from here is one story; the summary page is kept.
            url = r.get("source_url") or r.get("webflow_url")
            if not url:
                continue
            company = r.get("company") or ""
            out.append(Item(
                source="cases", source_id=r.get("webflow_url") or url, url=url,
                title=(f"{company}: " if company else "") + (r.get("title") or "")[:280],
                author=company or None,
                body=(r.get("short_summary") or "").strip() or None,
                lang="en", posted_at=t.isoformat(),
                metrics={"venue": ZENML_VENUE, "industry": r.get("industry") or "",
                         "summary_page": r.get("webflow_url") or ""},
            ))
        if fresh < len(rows):
            break
    print(f"  cases {ZENML_VENUE}: {len(out)} recent")
    return out


def fetch_cases() -> list[Item]:
    return _zenml() + _fetch("cases")


FEED_SOURCES = [
    # Added 2026-10-04 with hackernews removed. Of the 42 news links HN carried
    # in 10/1-10/4, the owner kept one outlet's own reporting worth reading at
    # the source; Bloomberg's feed answers an honest client and its robots.txt
    # leaves /feeds open. Headlines and standfirsts only - the articles are paid.
    Source("news", fetch_news, cadence="fast",
           note="Bloomberg Technology RSS; config/feeds.json"),
    # `ux_blogs` (UI/UX writing: NN/g, UX Collective, Figma, Smashing, Baymard,
    # JP design notes) was withdrawn on 2026-10-07 at the owner's word
    # ("UI/UXを廃止しよう"): the radar was more than the owner could read.
    # Its roster stays in config/feeds.json; registering it brings it back.
    # `ai_writers` (seven AI newsletters) was added and withdrawn on 2026-09-29
    # at the owner's word, before it had collected a single item.
    # Organisations' own accounts of how they built and ran AI in their work,
    # at the depth of process, numbers and failures (2026-09-29). The AI
    # community sources carried almost none: 18 of 2,365 gate-failing items in
    # one measured day, mostly personal anecdotes. ZenML plus the feeds that
    # reached that depth most often in the same day's survey; the ones ZenML
    # already ingests (DoorDash, Ramp, most AWS posts) are read directly only
    # where it lags. Delivered weekly, one conversation per domain; see
    # topics.judge_cases and digest.CASE_WEEKDAY.
    Source("cases", fetch_cases,
           note="AI deployment case studies (ZenML LLMOps DB, AWS ML customer posts, InfoQ talks, non-AI engineering blogs); config/feeds.json"),
]
