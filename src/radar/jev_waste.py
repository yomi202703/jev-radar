"""Which Jev money reached the reader, and which did not and why.

`radar cost --waste`. Every attributed call (an item-level verdict or error) is
followed to its item, and the item to what happened to it, in this order - the
first that applies is the answer:

  repeat           the same phase asked about the same item again
  delivered        the item went out in a digest
  sent as story    another item of its cluster went out instead
  never sent       its source is no longer active
  automated        its author is flagged as an automated reposter
  Jev dropped      the reading gate (relevance / noise) turned it away
  subject not sent the subject question answered one that is never sent
                   (topics.NOT_SENT: other_research, drop)
  judged late      by the time Jev was asked, the digest window had closed
  pending          its window is still open
  no digest ran    the window closed and no delivery ran inside it
  unexplained      eligible, a delivery ran, and it was not sent

"Jev dropped" and "subject not sent" are the price of the filter, not waste in
themselves; their share per source is what says whether a source is worth
filtering. The second is the dearer one: the subject question is ~4,900 tokens
against ~900 for the reading gate, and is asked only of items that passed it. The rest after
"delivered" and "pending" are money that did not need spending, or a delivery
that did not happen. Calls that name no item (UI reads, poster checks, ...)
are listed by the function that made them, from the billed lines, and appear
above as "no item".

The windows are digest.py's own constants, read from it, with the scheduled
24-hour digest. Nothing here calls Jev.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import digest, store, topics
from .collect import ITEM_SOURCES
from .events import LOG, PRICE_PER_MTOK
from .jev_ledger import LEDGER

JST = timezone(timedelta(hours=9))
DIGEST_HOURS = 24          # scripts/run-radar.ps1 -DigestHours default
ORDER = ["no item", "repeat", "delivered", "sent as story", "never sent", "automated",
         "Jev dropped", "subject not sent", "judged late", "pending", "no digest ran", "unexplained"]
AVOIDABLE = {"repeat", "never sent", "automated", "judged late", "no digest ran", "unexplained"}


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _usd(tok: float) -> float:
    return tok / 1_000_000 * PRICE_PER_MTOK


def _lines(path) -> list[dict]:
    out = []
    if not path.exists():
        return out
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _calls(lo: datetime, hi: datetime, by_title: dict) -> tuple[list[dict], list[dict]]:
    """Attributed calls in [lo, hi), and the billed lines. The ledger where it
    exists; before it began, the events file, matched to items by title."""
    ledger = _lines(LEDGER)
    start = min((_t(e["t"]) for e in ledger), default=None)
    calls, billed = [], []
    for e in ledger:
        t = _t(e["t"])
        if not (lo <= t < hi):
            continue
        if e["kind"] == "billed":
            billed.append(e)
        elif e["kind"] in ("verdict", "error"):
            calls.append({"t": t, "phase": e.get("phase"), "source": e.get("source"),
                          "item": e.get("item"), "tok": e.get("tok") or 0})
    for e in _lines(LOG):
        if e.get("kind") not in ("verdict", "error"):
            continue
        t = _t(e["t"])
        if not (lo <= t < hi) or (start and t >= start):
            continue
        ids = by_title.get((e.get("source"), (e.get("title") or "")[:160])) or [None]
        calls.append({"t": t, "phase": e.get("phase"), "source": e.get("source"),
                      "item": e.get("item_id") or ids[0], "tok": e.get("input_tokens") or 0})
    return calls, billed


def _window_end(it, now: datetime) -> datetime | None:
    src = it["source"]
    if src in topics.CASE_SOURCES:
        base, hours = it["fetched_at"], digest.CASE_HOURS
    else:
        base = it["fetched_at"] if src in digest.FETCH_WINDOWED else it["posted_at"]
        hours = max(DIGEST_HOURS, digest.DAILY_HOURS) if src in digest.DAILY_SOURCES \
            else DIGEST_HOURS
    if not base:
        return None
    end = _t(base) + timedelta(hours=hours)
    if src in digest.PUBLISHED_WINDOWED and it["posted_at"]:
        end = min(end, _t(it["posted_at"]) + timedelta(hours=digest.PUBLISHED_HOURS))
    return end


def classify(lo: datetime, hi: datetime) -> tuple[list[dict], list[dict]]:
    now = datetime.now(timezone.utc)
    with store.connect() as c:
        items = {r["id"]: r for r in c.execute(
            "SELECT id, source, title, author, posted_at, fetched_at, cluster_id FROM items")}
        by_title: dict = defaultdict(list)
        for r in items.values():
            by_title[(r["source"], r["title"][:160])].append(r["id"])
        delivered = {r[0] for r in c.execute("SELECT item_id FROM deliveries")}
        sent_clusters = {r[0] for r in c.execute(
            "SELECT COALESCE(i.cluster_id, i.id) FROM deliveries d JOIN items i ON i.id = d.item_id")}
        auto = {(r[0], r[1]) for r in c.execute(
            "SELECT author, source FROM author_verdicts WHERE automated >= ?",
            (store.AUTOMATED_FLOOR,))}
        gate = {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT item_id, relevance, noise FROM verdicts")}
        subject = {r[0]: r[1] for r in c.execute("SELECT item_id, topic FROM topic_verdicts")}
        ux = {i for i, t in subject.items() if t == "interaction_design"}
        runs = sorted({_t(r[0]) for r in c.execute(
            "SELECT attempted_at FROM sent_digests UNION SELECT sent_at FROM deliveries")})
    exempt = set(topics.GATE_EXEMPT) | set(topics.CASE_SOURCES)

    calls, billed = _calls(lo, hi, by_title)
    seen: set = set()
    for k in sorted(calls, key=lambda k: k["t"]):
        it = items.get(k["item"])
        key = (k["phase"], k["item"])
        if k["item"] is None:
            k["fate"] = "no item"
            continue
        if it is None:
            k["fate"] = "unexplained"
            k["why"] = "item not found"
            continue
        if key in seen:
            k["fate"] = "repeat"
        elif k["item"] in delivered:
            k["fate"] = "delivered"
        elif (it["cluster_id"] or it["id"]) in sent_clusters:
            k["fate"] = "sent as story"
        elif it["source"] not in ITEM_SOURCES:
            k["fate"] = "never sent"
        elif (it["author"], it["source"]) in auto:
            k["fate"] = "automated"
        elif it["source"] not in exempt and k["item"] in gate and (
                gate[k["item"]][1] is not None and gate[k["item"]][1] > digest.MAX_NOISE
                or (gate[k["item"]][0] or 0) < digest.MIN_RELEVANCE and k["item"] not in ux):
            k["fate"] = "Jev dropped"
        elif it["source"] not in exempt and subject.get(k["item"]) in topics.NOT_SENT:
            k["fate"] = "subject not sent"
        else:
            end = _window_end(it, now)
            if end is None:
                k["fate"] = "unexplained"
                k["why"] = "no date to window on"
            elif end < k["t"]:
                k["fate"] = "judged late"
            elif end > now:
                k["fate"] = "pending"
            elif not any(k["t"] <= r <= end for r in runs):
                k["fate"] = "no digest ran"
            else:
                k["fate"] = "unexplained"
        seen.add(key)
        k["title"] = it["title"]
        k["src"] = it["source"]
    return calls, billed


def _table(rows: list[list], head: list[str]) -> None:
    w = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    for r in [head, *rows]:
        print("  " + "  ".join(str(x).rjust(n) if i else str(x).ljust(n)
                               for i, (x, n) in enumerate(zip(r, w))))


def report(since: str | None, until: str | None, top: int) -> None:
    lo = datetime.fromisoformat(since).replace(tzinfo=JST) if since else \
        datetime.now(JST) - timedelta(days=2)
    hi = datetime.fromisoformat(until).replace(tzinfo=JST) + timedelta(days=1) if until else \
        datetime.now(JST) + timedelta(days=1)
    calls, billed = classify(lo, hi)
    if not calls and not billed:
        print("no calls in range")
        return
    total = sum(k["tok"] for k in calls)
    print(f"[where the money went]  {lo:%m-%d %H:%M} .. {min(hi, datetime.now(JST)):%m-%d %H:%M} JST,"
          f" {len(calls)} attributed calls, ${_usd(total):.4f}")
    by_fate: dict[str, int] = defaultdict(int)
    for k in calls:
        by_fate[k["fate"]] += k["tok"]
    rows = [[f, f"${_usd(by_fate[f]):.4f}", f"{by_fate[f] / (total or 1):.0%}",
             "avoidable" if f in AVOIDABLE else ""] for f in ORDER if by_fate.get(f)]
    _table(rows, ["fate", "usd", "share", ""])
    avoid = sum(v for f, v in by_fate.items() if f in AVOIDABLE)
    print(f"  avoidable: ${_usd(avoid):.4f} ({avoid / (total or 1):.0%})")

    print("\n[phase x source]  usd by fate; $/sent = all spend on the row / items delivered")
    cell: dict = defaultdict(lambda: defaultdict(int))
    sent: dict = defaultdict(set)
    for k in calls:
        row = (k["phase"], k.get("src") or k["source"] or "-")
        cell[row][k["fate"]] += k["tok"]
        if k["fate"] == "delivered":
            sent[row].add(k["item"])
    fates = [f for f in ORDER if by_fate.get(f)]
    rows = []
    for row, v in sorted(cell.items(), key=lambda kv: -sum(kv[1].values()))[:top]:
        tok = sum(v.values())
        rows.append([row[0], row[1][:16], f"${_usd(tok):.4f}",
                     *[f"{_usd(v.get(f, 0)):.4f}" if v.get(f) else "." for f in fates],
                     f"${_usd(tok) / len(sent[row]):.4f}" if sent[row] else "-"])
    _table(rows, ["phase", "source", "usd", *fates, "$/sent"])

    print("\n[billed, by the function that asked]  attributed = also in a per-item event")
    att: dict[str, int] = defaultdict(int)
    for k in calls:
        att[k["phase"] or "-"] += k["tok"]
    b: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for e in billed:
        b[e.get("by") or "?"][0] += 1
        b[e.get("by") or "?"][1] += e.get("tok") or 0
        b[e.get("by") or "?"][2] += bool(e.get("err"))
    if b:
        _table([[by, n, err, f"{tok:,}", f"${_usd(tok):.4f}"]
                for by, (n, tok, err) in sorted(b.items(), key=lambda kv: -kv[1][1])],
               ["caller", "calls", "err", "tokens", "usd"])
        btot = sum(v[1] for v in b.values())
        print(f"  billed ${_usd(btot):.4f} vs attributed ${_usd(total):.4f}:"
              f" ${_usd(btot - total):.4f} was spent on calls that name no item")
    else:
        print("  the ledger has no billed lines in this range yet (it began with this version)")

    print("\n[examples of avoidable spend]")
    for f in ORDER:
        if f not in AVOIDABLE or not by_fate.get(f):
            continue
        ex = sorted((k for k in calls if k["fate"] == f), key=lambda k: -k["tok"])[:3]
        print(f"  {f}:")
        for k in ex:
            print(f"    {k['t'].astimezone(JST):%m-%d %H:%M} {k['phase']:<13} "
                  f"{(k.get('src') or '-'):<10} {k['tok']:>5}  {(k.get('title') or k.get('why') or '')[:60]}")
