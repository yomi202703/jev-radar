"""Chinese-language developer forums read through their own public feeds.

Added 2026-12-05 at the owner's word, alongside linux.do. Both answer an honest
client: V2EX publishes a JSON API and its robots.txt leaves /api open; NodeSeek
publishes an RSS feed on its own subdomain while the site itself sits behind a
Cloudflare check, which is not answered. Lobsters was asked for in the same
breath and is not here: its robots.txt disallows every crawler it does not
name.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone

from ..store import Item
from .base import Source, get_json, get_text

HEADERS = {"User-Agent": "jev-radar/1.0"}

V2EX_LISTS = ("https://www.v2ex.com/api/topics/latest.json",
              "https://www.v2ex.com/api/topics/hot.json")
# The 推广 node is the site's own advertising board.
V2EX_SKIP_NODES = ("promotions",)

# The feed carries the latest 20 posts, which on 2026-12-05 was 13 minutes of
# the forum: an hourly read keeps about a quarter of it. Accepted - the board
# is mostly hosting deals, and what matters surfaces in its titles.
NODESEEK_RSS = "https://rss.nodeseek.com/"


def _clean(text: str) -> str | None:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip() or None


def fetch_v2ex() -> list[Item]:
    seen: dict[str, Item] = {}
    for url in V2EX_LISTS:
        try:
            topics = get_json(url, headers=HEADERS)
        except Exception as exc:
            print(f"  v2ex {url.rsplit('/', 1)[-1]}: {str(exc)[:80]}")
            continue
        for t in topics:
            node = (t.get("node") or {}).get("name") or ""
            if node in V2EX_SKIP_NODES or t.get("deleted"):
                continue
            link = (t.get("url") or "").split("#")[0]
            if not link or link in seen:
                continue
            seen[link] = Item(
                source="v2ex", source_id=str(t["id"]), url=link,
                title=html.unescape(t.get("title") or "")[:300],
                author=(t.get("member") or {}).get("username"),
                body=_clean(t.get("content") or ""),
                lang="zh",
                posted_at=datetime.fromtimestamp(t["created"], timezone.utc).isoformat(),
                metrics={"replies": t.get("replies", 0), "node": node},
            )
    print(f"  v2ex: {len(seen)}")
    return list(seen.values())


def fetch_nodeseek() -> list[Item]:
    import feedparser
    try:
        text = get_text(NODESEEK_RSS, accept="application/rss+xml", headers=HEADERS)
    except Exception as exc:
        print(f"  nodeseek: {str(exc)[:80]}")
        return []
    # An HTML page where the feed should be is the site's bot check. Not ours
    # to answer.
    if text.lstrip()[:15].lower().startswith(("<!doctype html", "<html")):
        print("  nodeseek: HTML が返った（確認画面）。読まない。")
        return []
    out = []
    for e in feedparser.parse(text).entries:
        st = e.get("published_parsed")
        if not st or not e.get("link"):
            continue
        m = re.search(r"/post-(\d+)", e.link)
        out.append(Item(
            source="nodeseek", source_id=m.group(1) if m else e.link, url=e.link,
            title=html.unescape(e.get("title") or "")[:300],
            author=e.get("author"),
            body=_clean(e.get("summary", "")),
            lang="zh",
            posted_at=datetime(*st[:6], tzinfo=timezone.utc).isoformat(),
            metrics={"category": ",".join(t.get("term", "") for t in e.get("tags") or [])},
        ))
    print(f"  nodeseek: {len(out)}")
    return out


FORUM_SOURCES = [
    Source("v2ex", fetch_v2ex, cadence="fast", note="V2EX API (latest + hot)"),
    Source("nodeseek", fetch_nodeseek, cadence="fast", note="NodeSeek RSS (latest 20)"),
]
