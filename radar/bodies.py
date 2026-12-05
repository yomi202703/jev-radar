"""Fetch the body of a post that arrived without one.

One source hands over a title and nothing else. (Hacker News was the other
until 2026-10-04, when the source was removed; its page fetch went with it.)

linux.do: the fetcher reads the `/latest` listing, so what it stores is the
listing row - title, tags, reply count. All 520 items in the same window were
under 300 characters, and the 【开源自荐】 posts, which are people introducing
their own open-source tools, came out at `depth` 0.05 to 0.62 with `hands_on`
0.73 to 0.83. High hands, no depth: exactly the shape of a post whose body was
never read.

This is not a threshold problem. `depth` is judged on the body; with no body
there is nothing for it to be wrong about, and lowering the gate would admit
every listing row along with them.

Every attempt is recorded either way so it is never repeated.

linux.do answers 403 to a plain request - it sits behind Cloudflare - so its pages are read by
the browser that already visits the site with the profile that already has its
clearance. If that browser is shown a verification screen, this stops. Nothing
here answers one.

A body that changes must be judged again, so the item's verdict is deleted and
the next `classify` pass picks it up. That is a few hundred items a day at the
item rate, not a re-judge of the corpus: `taxonomy.VERSION` does not move.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from . import store

# Under this many characters a body is a headline, not a body.
THIN = store.BODY_THIN
# What is kept. Past a few thousand characters a thread is repeating itself.
MAX_BODY = 3_000
# Per source, per run. A day's cut is about 40; this is the ceiling for the day
# a source floods, so one run cannot turn into an hour of page loads.
MAX_PER_RUN = 80

DROP = re.compile(
    r"(?is)<(script|style|nav|header|footer|form|aside|svg|noscript)[^>]*>.*?</\1>")
TAGS = re.compile(r"<[^>]+>")


# No relevance gate: relevance would be judged on a title, and there is no body
# for it to have been judged on. linux.do is read from `/latest`, so every stored body is the listing row - title, tags,
# reply count - and 1840 of 1973 rows are under 100 characters. Relevance then
# sits under the gate for 1870 of them, the fetch never runs, and the body that
# would raise it never arrives. The loop closed on itself: judged thin because
# there is nothing there, and nothing fetched because it is judged thin.
#
# So for these the gate is capacity, not a score. Inflow is about 300 items a
# day against 80 per hourly run, and one fetch now returns the whole topic, so
# every item can be opened and there is nothing to rank.
# Only threads started within the digest window (24 hours on posted_at) are
# opened. /latest lists threads by their last activity, so a 2025 thread with a
# new reply arrives too, and a thread opened later than this is judged after its
# window has closed: it can never be sent, and a thread without a body is never
# judged (store.unjudged). 1,537 threads were waiting on 2026-10-03, some
# started in March 2025.
NO_GATE_HOURS = 24


def _pending(source: str, limit: int) -> list[sqlite3.Row]:
    # Only the unjudged: an item judged on its title before 2026-09-28 keeps that
    # verdict, since fetching its thread now would buy a second judgement.
    since = (datetime.now(timezone.utc) - timedelta(hours=NO_GATE_HOURS)).isoformat(
        timespec="seconds")
    # The item has no verdict yet: store.unjudged holds it back until its body
    # is here, so the join must not require one.
    with store.connect() as conn:
        return list(conn.execute(
            """SELECT i.id, i.url, i.title, i.body, i.metrics
                 FROM items i LEFT JOIN verdicts v ON v.item_id = i.id
                WHERE i.source = ?
                  AND (i.body IS NULL OR length(i.body) < ?)
                  AND v.item_id IS NULL AND i.posted_at >= ?
                  AND (i.metrics IS NULL OR i.metrics NOT LIKE '%"body_from"%')
                ORDER BY i.posted_at DESC
                LIMIT ?""",
            # No like floor here. The thread fetch is where `like_count` comes
            # from - the /latest listing carries no counts - so a floor on this
            # side meant no thread was ever opened, none got a count, and from
            # 9/30 to 10/3 not one linux.do item was judged (0 of 867 collected
            # 10/1-10/2). The floor stays where it belongs, on judging
            # (store.unjudged). Opening a page costs no Jev call.
            (source, THIN, since, limit)))


def _redate(conn: sqlite3.Connection, item_id: str, created: str | None) -> bool:
    """Replace a fetch-time stand-in with the thread's own creation time.

    linux.do /latest is ordered by last activity, not by creation, so a thread
    opened weeks ago comes back to its top whenever someone replies. On
    2026-09-29 the evening digest's first 20 linux.do items held 10 such threads,
    the oldest opened on 8/20, all stamped with that day's fetch time and so
    presented as that day's news. With the real date they fall out of the window
    the way any old item does.
    """
    if not created:
        return False
    try:
        t = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return False
    conn.execute("UPDATE items SET posted_at = ? WHERE id = ?",
                 (t.astimezone(timezone.utc).isoformat(timespec="seconds"), item_id))
    return True


def _store(rows: list[sqlite3.Row], got: list[tuple[str, str, str]],
           extra: dict[str, dict] | None = None) -> int:
    """Write the bodies, mark every attempt, drop the verdicts that went stale."""
    by_id = {r["id"]: r for r in rows}
    extra = extra or {}
    kept = 0
    with store.connect() as conn:
        for item_id, text, route in got:
            redated = _redate(conn, item_id, (extra.get(item_id) or {}).pop("created_at", None))
            old = by_id[item_id]["body"] or ""
            m = json.loads(by_id[item_id]["metrics"] or "{}")
            if redated:
                m["date_from"] = "topic"
            if len(text) <= len(old):
                # Tried, nothing there. Recorded so it is not tried again.
                m["body_from"] = ""
                m.update(extra.get(item_id) or {})
                conn.execute("UPDATE items SET metrics = ? WHERE id = ?",
                             (json.dumps(m, ensure_ascii=False), item_id))
                continue
            m["body_from"] = route
            # Counts the fetch happened to return. Worth keeping whatever the
            # body did: a reply count is evidence about a thread that a title
            # cannot carry, and it arrived for free.
            m.update(extra.get(item_id) or {})
            conn.execute("UPDATE items SET body = ?, metrics = ? WHERE id = ?",
                         (text, json.dumps(m, ensure_ascii=False), item_id))
            # The verdict was reached on a body that no longer exists.
            conn.execute("DELETE FROM verdicts WHERE item_id = ?", (item_id,))
            kept += 1
    return kept


# ----------------------------------------------------------------- linux.do
# Read through Discourse's own JSON rather than off the page. `/t/topic/<id>.json`
# returns the topic: `posts_count`, `views`, `like_count`, and `post_stream.posts`
# with every post's rendered `cooked`. That is a documented shape rather than an
# assertion about someone's markup, and it answers the whole question in one
# request - which posts exist, how many replies there are, and what they say.
#
# The replies are the point. A forum listing carries a title; the thing worth
# reading is underneath it. `Grok 4.7 已发布, 性能直逼 Opus 5` is 52 characters and
# was judged 0.43 on them; its first reply says the model can stand in for Opus 5
# at half the price with context raised to 500K, and there are 43 more. Reading
# only the opening post - which is what `#post_1 .cooked` did - throws that away
# on a site whose value is the discussion.
#
# Cloudflare still sits in front, so this goes through the browser that already
# holds the clearance. If it is shown a verification screen, this stops. Nothing
# here answers one.
POSTS_KEPT = 30
# One reply of pure agreement is furniture. Kept anyway rather than filtered:
# what is thin is for the judge to say, and a thread of nothing but thanks should
# read as thin rather than be edited into looking substantial.
MIN_POST = 2


def _topic_text(raw: str) -> tuple[str, dict]:
    """The thread as text, and the counts that came with it."""
    d = json.loads(raw)
    counts = {k: d[k] for k in ("posts_count", "views", "like_count") if k in d}
    # The listing gave no date, so the item was stamped with the fetch time;
    # this is when the thread was opened. `_store` puts it in `posted_at`.
    if d.get("created_at"):
        counts["created_at"] = d["created_at"]
    out = []
    for post in (d.get("post_stream", {}).get("posts") or [])[:POSTS_KEPT]:
        text = " ".join(html_mod.unescape(
            TAGS.sub(" ", DROP.sub(" ", post.get("cooked") or ""))).split())
        if len(text) < MIN_POST:
            continue
        who = post.get("username") or ""
        n = post.get("post_number")
        out.append(f"#{n} {who}: {text}" if n != 1 else text)
    return " / ".join(out)[:MAX_BODY], counts


def linuxdo(limit: int = MAX_PER_RUN) -> dict:
    rows = _pending("linuxdo", limit)
    if not rows:
        return {"checked": 0, "filled": 0}
    from playwright.sync_api import sync_playwright

    from .sources.browser import NAV_TIMEOUT, _challenged, _context

    got: list[tuple[str, str, str]] = []
    counts: dict[str, dict] = {}
    with sync_playwright() as pw:
        ctx = _context(pw)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(NAV_TIMEOUT)
            for r in rows:
                url = re.sub(r"/+$", "", r["url"]) + ".json"
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
                    page.wait_for_timeout(600)
                except Exception:
                    got.append((r["id"], "", "topic"))
                    continue
                if _challenged(page):
                    print("bodies/linuxdo: 確認画面が出たので中断した")
                    break
                try:
                    text, got_counts = _topic_text(page.inner_text("body"))
                except Exception:
                    # Not JSON: a deleted topic, or a login wall answering with
                    # a page. Recorded as an attempt so it is not repeated.
                    got.append((r["id"], "", "topic"))
                    continue
                counts[r["id"]] = got_counts
                got.append((r["id"], text, "topic"))
        finally:
            ctx.close()
    kept = _store(rows, got, extra=counts)
    print(f"bodies/linuxdo: {kept}/{len(got)} 件に本文が入った"
          f"（返信込み、1件あたり最大 {POSTS_KEPT} 投稿）")
    return {"checked": len(got), "filled": kept}


def fill(limit: int = MAX_PER_RUN, browser: bool = True) -> dict:
    # linux.do bodies are read through the shared profile; beside a delivery
    # holding it they wait for the next pass.
    out = {"linuxdo": linuxdo(limit) if browser else {"checked": 0, "filled": 0}}
    if not any(v["filled"] for v in out.values()):
        print("bodies: 取りに行くものがない")
    return out
