"""Durable coverage watermarks for official news collectors."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from urllib.parse import urlsplit

MAX_DAYS = 30
OVERLAP = timedelta(days=2)
GITHUB_GROUP = "@github-orgs"


def load(conn: sqlite3.Connection) -> dict[str, dict]:
    try:
        rows = conn.execute("SELECT source_id, state FROM org_source_coverage")
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return {}
    return {r[0]: json.loads(r[1]) for r in rows}


def window(now: datetime, days: int, old: dict, identity: str) -> tuple[datetime, bool]:
    baseline = now - timedelta(days=min(days, MAX_DAYS))
    if old.get("identity") != identity:
        return baseline, False
    target = old.get("pending_from") or old.get("covered_through")
    target = datetime.fromisoformat(target) if target else baseline
    if not old.get("pending_from"):
        target -= OVERLAP
    start = min(baseline, target)
    return max(now - timedelta(days=MAX_DAYS), start), start < baseline or bool(old.get("pending_from"))


def result(now: datetime, start: datetime, identity: str, old: dict, status: str,
           count: int = 0, reason: str = "") -> dict:
    if old.get("identity") != identity:
        old = {}
    prior = old.get("pending_from")
    expired = old.get("older_gap")
    last = old.get("covered_through")
    lost = (datetime.fromisoformat(prior) if prior else
            datetime.fromisoformat(last) if last else None)
    if lost and lost < start:
        expired = expired or lost.isoformat()
    complete = status in ("items", "empty")
    return {
        "identity": identity,
        "checked_at": now.isoformat(),
        "status": status,
        "count": count,
        "reason": reason,
        "covered_through": now.isoformat() if complete else old.get("covered_through"),
        "unread_since": None if complete else (
            old.get("unread_since") or old.get("covered_through") or now.isoformat()),
        "pending_from": None if complete else (prior or start.isoformat()),
        "older_gap": expired,
    }


def identity(src: dict) -> str:
    # A new URL/parser is a new observation; do not show the old source's status.
    # Persist only a digest and no source credentials or raw errors.
    import hashlib
    keys = ("url", "extra_urls", "render", "post_prefix", "post_dir", "sections",
            "blocks", "block_dates", "gh_releases", "hf_author", "article_date_only",
            "not_posts", "sitemap")
    data = {k: src[k] for k in keys if k in src}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def safe_url(url: str) -> str | None:
    # Links are drawn only from configured public HTTPS endpoints.
    p = urlsplit(url)
    return url if p.scheme == "https" and p.hostname and not (p.username or p.password) else None
