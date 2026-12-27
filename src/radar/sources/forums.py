"""Read NodeSeek through its public RSS feed."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone

from ..store import Item
from .base import Source, get_text

HEADERS = {"User-Agent": "jev-radar/1.0"}

# The feed carries the latest 20 posts, which on 2026-12-05 was 13 minutes of
# the forum: an hourly read keeps about a quarter of it. Accepted - the board
# is mostly hosting deals, and what matters surfaces in its titles.
NODESEEK_RSS = "https://rss.nodeseek.com/"


def _clean(text: str) -> str | None:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip() or None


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
    Source("nodeseek", fetch_nodeseek, cadence="fast", note="NodeSeek RSS (latest 20)"),
]
