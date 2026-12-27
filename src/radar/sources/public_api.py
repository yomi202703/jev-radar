"""Sources reachable without any login."""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

from .. import store
from ..store import Item
from .base import Source, get_json, get_text

# ------------------------------------------------------ HF trending models
# What practitioners are actually downloading, whoever released it - the
# releases the org_blogs `hf_author` list cannot know about in advance. On
# 2026-09-29, 26 of the 30 trending models were under 30 days old, and 8 of
# those were someone else's model again (quantized or an adapter), which HF
# records in the `base_model:<relation>:` tags; fine-tunes are kept, since a
# distillation or an RL run is new work.
HF_TRENDING = "https://huggingface.co/api/models?sort=trendingScore&limit={n}"
HF_TRENDING_DAYS = 30
HF_REPACK_RELATIONS = ("base_model:quantized:", "base_model:adapter:")


def fetch_hf_trending(n: int = 30) -> list[Item]:
    from .org_blogs import HF_REPACK, README_CHARS
    h = {"User-Agent": "jev-radar/1.0"}
    since = datetime.now(timezone.utc) - timedelta(days=HF_TRENDING_DAYS)
    out = []
    for m in get_json(HF_TRENDING.format(n=n), headers=h):
        mid = m.get("id") or ""
        try:
            t = datetime.fromisoformat((m.get("createdAt") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if t < since or HF_REPACK.search(mid.split("/")[-1]):
            continue
        if any(tag.startswith(HF_REPACK_RELATIONS) for tag in m.get("tags") or []):
            continue
        try:
            readme = get_text(f"https://huggingface.co/{mid}/raw/main/README.md",
                              timeout=20, headers=h)
            # YAML front matter is tags and licence, not what the model is.
            readme = re.sub(r"(?s)\A---.*?\n---\s*", "", readme)
            body = " ".join(readme.split())[:README_CHARS] or None
        except Exception:
            body = None
        url = f"https://huggingface.co/{mid}"
        out.append(Item(
            source="hf_trending", source_id=url, url=url,
            title=f"{mid} (Hugging Face trending)", author=mid.split("/")[0],
            body=body, lang="en", posted_at=t.isoformat(),
            metrics={"trending": m.get("trendingScore"), "likes": m.get("likes"),
                     "downloads": m.get("downloads"), "task": m.get("pipeline_tag") or ""},
        ))
    return out


# ------------------------------------------------------------ The Information
TI_FEED = "https://www.theinformation.com/feed"


def _feed_time(e) -> str | None:
    """Stored in the same shape as every other `posted_at` (`+00:00`, not `Z`):
    the digest window compares these as strings."""
    st = e.get("published_parsed") or e.get("updated_parsed")
    if not st:
        return None
    return datetime(*st[:6], tzinfo=timezone.utc).isoformat()


def fetch_theinformation_feed() -> list[Item]:
    """The publisher's own Atom feed: headline, author, date and a ~1000-char lede.

    The browser source reads the front page and never saw a `/briefings/` item:
    0 in the corpus. Compared against the feed on 2026-09-28, 10 of its 20
    entries were missing and 9 of those 10 were briefings - short news items,
    many of them AI (Anthropic v. Pentagon, Amodei at the White House, OpenAI's
    new misbehavior count). 51 items in 7 days was that gap, not a quiet week.

    Items keep source="theinformation" so this and the front page are one row
    per article. The feed files newsletters under `/articles/<slug>` where the
    front page used `/newsletters/<name>/<slug>`, so the key is checked by slug
    against what is already stored; otherwise one column would arrive twice.

    Fetched with a plain User-Agent, not the browser one in `base.UA`: the feed
    answers an honest client (checked with curl), so there is nothing to borrow.
    """
    import feedparser
    feed = feedparser.parse(get_text(TI_FEED, accept="application/atom+xml",
                                     headers={"User-Agent": "jev-radar/1.0"}))
    with store.connect() as conn:
        known = {u.rstrip("/").rsplit("/", 1)[-1] for (u,) in conn.execute(
            "SELECT url FROM items WHERE source = 'theinformation'")}
    out: list[Item] = []
    for e in feed.entries:
        url = e.link.split("?")[0].rstrip("/")
        slug = url.rsplit("/", 1)[-1]
        if slug in known:
            continue
        body = html.unescape(re.sub(r"<[^>]+>", " ", e.get("summary", "")))
        out.append(Item(
            source="theinformation", source_id=url, url=url,
            title=(e.get("title") or "")[:300],
            author=e.get("author"),
            body=re.sub(r"\s+", " ", body).strip() or None,
            lang="en",
            posted_at=_feed_time(e),
            metrics={"via": "feed"},
        ))
    return out


PUBLIC_SOURCES = [
    # hackernews was here until 2026-10-04. Its news traced to outlets the owner
    # does not want and to official posts now read at the source (org_blogs,
    # GitHub, Apple Developer); the rest was personal posts. Removed at the owner's word.
    Source("hf_trending", fetch_hf_trending,
           note="huggingface.co/api/models sort=trendingScore, created within 30 days, no requantizations"),
    # Items land as source="theinformation"; the separate name is so the health
    # table can say which of the two entrances answered.
    Source("theinformation_feed", fetch_theinformation_feed, cadence="fast",
           note="publisher Atom feed; carries the briefings the front page lacks"),
]
