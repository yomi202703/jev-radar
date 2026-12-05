"""Does every source still reach the reader, or has one gone quiet?

A source can stop contributing at four different places, and only the first one
says anything out loud:

1. collection - `runs` records it, so a dead session or a 403 is already visible
2. judging - collected but never judged, which is a stalled `classify`
3. the window - judged but nothing passes the reading gate, so a source can be
   healthy and still never appear in anything that arrives
4. delivery - in the window but never in a conversation, which is what the
   bucket and automated-poster filters do on purpose, and what a bug does by
   accident

Stage 3 and 4 are the ones nobody would notice. `jiqizhixin` was removed because
its listing went away and every fetch returned zero - that was stage 1, and it
was obvious. A source whose items all land in `community`, or all sit under the
relevance floor, disappears from the delivery just as completely while every run
keeps reporting `ok`.

So this counts all four per source and says which stage each one dies at. It
reads the database and nothing else: no API call, no page fetch, so it can run
at the end of every pass.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import digest, store, taxonomy

# Sources whose items are filed under another source's name on purpose.
ALIASED: dict[str, str] = {}


def _hours_since(stamp: str | None, now: datetime) -> float | None:
    """How old the newest item is. Next to the window size, this is the whole story."""
    if not stamp:
        return None
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return round((now - when).total_seconds() / 3600, 1)


def _rows(hours: int) -> list[dict]:
    from .collect import ALL_SOURCES

    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    daily = (now - timedelta(hours=max(hours, digest.DAILY_HOURS))).isoformat(
        timespec="seconds")
    out = []
    with store.connect() as conn:
        for src in ALL_SOURCES:
            name = src.name
            last = conn.execute(
                "SELECT started_at, status, fetched, detail FROM runs"
                " WHERE source = ? ORDER BY started_at DESC LIMIT 1", (name,)).fetchone()
            key = ALIASED.get(name, name)
            # The window has to be the one the digest uses, or this reports a
            # source as stuck when the digest is reading it perfectly well. That
            # is two choices, not one: how far back it reaches, and which
            # timestamp it is measured on. `org_blogs` is stamped 00:00:00 by its
            # feeds, so the second one is not a detail - measured on `posted_at`
            # this reported 0 in the window for a source the digest now reads.
            window = (daily if key in digest.DAILY_SOURCES else cutoff)
            when = ("fetched_at" if key in digest.FETCH_WINDOWED else "posted_at")
            collected = conn.execute(
                "SELECT COUNT(*) FROM items WHERE source = ? AND fetched_at >= ?",
                (key, cutoff)).fetchone()[0]
            in_window = conn.execute(
                f"SELECT COUNT(*) FROM items WHERE source = ? AND {when} >= ?",
                (key, window)).fetchone()[0]
            judged = conn.execute(
                "SELECT COUNT(*) FROM items i JOIN verdicts v ON v.item_id = i.id"
                " AND v.taxonomy = ? WHERE i.source = ? AND i.fetched_at >= ?",
                (taxonomy.VERSION, key, cutoff)).fetchone()[0]
            passing = conn.execute(
                f"""SELECT COUNT(*) FROM items i JOIN verdicts v ON v.item_id = i.id
                      AND v.taxonomy = ?
                     WHERE i.source = ? AND i.{when} >= ?
                       AND v.relevance >= ? AND v.noise <= ?""",
                (taxonomy.VERSION, key, window,
                 digest.MIN_RELEVANCE, digest.MAX_NOISE)).fetchone()[0]
            delivered = conn.execute(
                "SELECT COUNT(*) FROM items i JOIN deliveries d ON d.item_id = i.id"
                " WHERE i.source = ? AND d.sent_at >= ?", (key, cutoff)).fetchone()[0]
            # What the window is throwing away: past the gate, never delivered,
            # and older than the cutoff. This is the column that says whether the
            # window is the right size, and it is the one nothing used to show.
            outside = conn.execute(
                f"""SELECT COUNT(*) FROM items i JOIN verdicts v ON v.item_id = i.id
                      AND v.taxonomy = ?
                     WHERE i.source = ? AND i.{when} IS NOT NULL
                       AND i.{when} < ?
                       AND v.relevance >= ? AND v.noise <= ?
                       AND i.id NOT IN (SELECT item_id FROM deliveries)""",
                (taxonomy.VERSION, key, window,
                 digest.MIN_RELEVANCE, digest.MAX_NOISE)).fetchone()[0]
            # The age of the column the window is measured on, not always
            # `posted_at`. Reporting an org_blogs post as 44 hours old next to a
            # 36-hour window, when the window is counted from the fetch, flags
            # 窓の外 on a source that is inside it.
            newest = conn.execute(
                f"SELECT MAX({when}) FROM items WHERE source = ?", (key,)).fetchone()[0]
            out.append({
                "source": name, "alias": ALIASED.get(name),
                "when": when,
                "status": last["status"] if last else "-",
                "last": (last["started_at"][:16] if last else "-"),
                "detail": (last["detail"] or "") if last else "",
                "collected": collected, "in_window": in_window, "judged": judged,
                "passing": passing, "delivered": delivered, "outside": outside,
                "age": _hours_since(newest, now),
                "window_hours": (max(hours, digest.DAILY_HOURS)
                                 if key in digest.DAILY_SOURCES else hours),
            })
    return out


def _stage(r: dict) -> str:
    """Where this source stops, or empty when it reaches the reader."""
    if r["status"] in ("auth_required", "error"):
        return f"収集で止まっている（{r['status']}）"
    if r["alias"]:
        return ""      # counted under the source it stores as
    if not r["collected"]:
        return "1 収集ゼロ"
    if not r["judged"]:
        return "2 判定されていない"
    if not r["in_window"]:
        return "3 窓より古い投稿しか無い（収集が日次、窓が追い越している）"
    if not r["passing"]:
        return "3 読む条件で全部落ちている"
    if not r["delivered"]:
        return "4 条件は通っているが届いていない"
    return ""


def _window(rows: list[dict]) -> None:
    """Is the window the right size? Three numbers per source answer it.

    `窓` is how far back that source is read, `最新` how old its newest item is,
    and `窓外` how many items past the reading gate sit outside the window with
    nothing ever delivered. When 最新 is larger than 窓 the source cannot appear
    at all, whatever the rest of the pipeline does.
    """
    print()
    print("窓の確認 ── 最新が窓より古いソースは、何をしても配信に出てこない")
    print("  基準は窓を測る時刻。org_blogs はフィードが日付しか出さないので取得時刻で測る")
    print(f"  {'ソース':14s} {'基準':>8s} {'窓(h)':>6s} {'最新(h前)':>9s} {'窓内':>5s} "
          f"{'窓外の未送信':>11s}")
    for r in rows:
        if r["alias"]:
            continue
        age = "-" if r["age"] is None else f"{r['age']:.1f}"
        flag = ""
        if r["age"] is not None and r["age"] > r["window_hours"]:
            flag = "  ← 窓の外"
        base = "取得" if r["when"] == "fetched_at" else "投稿"
        print(f"  {r['source']:14s} {base:>8s} {r['window_hours']:6d} {age:>9s} "
              f"{r['in_window']:5d} {r['outside']:11d}{flag}")
    total = sum(r["outside"] for r in rows if not r["alias"])
    print(f"  窓の外で未送信のまま止まっているもの 合計 {total} 件")


def report(hours: int = 24, quiet: bool = False) -> dict:
    """Print one line per source. Returns the sources that do not reach the reader."""
    rows = _rows(hours)
    stuck = {r["source"]: _stage(r) for r in rows if _stage(r)}
    if not quiet:
        print(f"ソース網羅（直近 {hours} 時間）")
        print(f"  {'ソース':14s} {'最終実行':17s} {'状態':13s} "
              f"{'収集':>5s} {'判定':>5s} {'窓内':>5s} {'通過':>5s} {'配信':>5s}  止まっている段")
        for r in rows:
            note = stuck.get(r["source"], "")
            if r["alias"] and not note:
                note = f"（{r['alias']} に入る）"
            print(f"  {r['source']:14s} {r['last']:17s} {r['status']:13s} "
                  f"{r['collected']:5d} {r['judged']:5d} {r['in_window']:5d} {r['passing']:5d} "
                  f"{r['delivered']:5d}  {note}")
        if stuck:
            print(f"届いていないソース {len(stuck)} 件: " + "、".join(stuck))
            for name in stuck:
                detail = next((r["detail"] for r in rows if r["source"] == name), "")
                if detail:
                    print(f"    {name}: {detail[:140]}")
        else:
            print("すべてのソースが読者まで届いている")
        _window(rows)
    return stuck
