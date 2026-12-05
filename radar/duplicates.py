"""Did the same thing go out twice? Checked against what was actually sent.

Separate paths produced a duplicate once, and only one of them was visible
from the guard tables:

1. the output folder held two passes at once, so `alibaba.txt` and
   `alibaba-1.txt` sat side by side with the same items in them
2. `deliveries` answered "has this item gone out" while the digest sends one
   line per cluster, so a member collected after the send became a new lead and
   carried an already-delivered subject out again

Each was fixed, and each fix is a claim about the future. This checks the claim
rather than the code: it reads the text that was put into the composer, recorded
in `sent_digests.prompt`, and counts repeats in it. A rule that fires is a
violation - the guard it belongs to did not hold, and the number is the evidence.

The prompt is the right thing to read because it is the last artifact before the
reader. Every stage upstream can be correct and the delivered text still repeat
itself; the reverse cannot happen. Conversations sent before the column existed
have no text, so they are counted as unchecked rather than as passing - a check
that reports a clean result over rows it could not read is worse than no check.

Reads the database and nothing else. No API call, no page fetch.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import dedup, store

# One entry as `_entry` writes it: a number, the title, then the URL indented
# under it. Parsed rather than re-derived from the database on purpose - the
# question is what the reader received, not what the builder meant to send.
ENTRY = re.compile(r"^\s*(\d+)[.)]\s+(.+)$")
URL = re.compile(r"^\s+(https?://\S+)\s*$")
# Titles this short collide honestly. Same line dedup draws.
MIN_TITLE = 18

# When the cluster-level delivery guard and the removal-marker filter landed.
# Everything sent before it was sent without them, so a repeat from back then is
# the bug being described rather than the guard failing, and counting it as a
# violation would leave this check permanently red - which is the same as off.
# Reported separately and by count, not hidden: the past is evidence that the
# path was real. Moving this line forward to quiet a fresh violation would be
# lying to the check, so it moves only when a guard actually changes.
GUARD_SINCE = "2026-09-26T12:00:00"


# A send that was opened and never closed, with nothing to point at. The row is
# written before anything is typed, on purpose, so that a send whose confirmation
# fails is still refused next time - which means a row in this state is the normal
# trace of a run that died, and its text was never read by anyone.
#
# It has to be excluded here or this monitor accuses itself. The send died at
# 03:01 on 2026-09-27 and was resumed at 03:43; two posts in it were then
# reported as arriving twice, because the dead conversation's prompt was
# being counted as delivered text. Every future crash mid-send would have left a
# permanent duplicate in the report. `sendcheck` owns this case as a rule of its
# own, which is where it belongs: the question there is whether the record claims
# more than happened, and the question here is what reached the reader.
def _delivered(row: dict) -> bool:
    return bool(row["url"]) or row["state"] not in ("attempted", "failed")


def _sent(days: int) -> list[dict]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(
        timespec="seconds")
    with store.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT attempted_at, org, slug, state, url, prompt FROM sent_digests"
            " WHERE attempted_at >= ? ORDER BY attempted_at", (cutoff,))]
    return [r for r in rows if _delivered(r)]


def _entries(prompt: str) -> list[dict]:
    """The lines of one conversation: title, normalized title, URL."""
    out: list[dict] = []
    lines = (prompt or "").splitlines()
    for i, line in enumerate(lines):
        m = ENTRY.match(line)
        if not m:
            continue
        title = m.group(2).strip()
        url = ""
        for nxt in lines[i + 1:i + 3]:
            u = URL.match(nxt)
            if u:
                url = u.group(1)
                break
        out.append({"title": title, "norm": dedup.norm_title(title), "url": url})
    return out


def _reconstructed(days: int) -> dict[str, dict]:
    """Every conversation that was delivered, rebuilt from the delivery record.

    The text is the better evidence and it exists only from the day the column
    did. But the record is not silent about composition either: `deliveries`
    carries the conversation URL, so which items went into which conversation is
    recoverable, and `items` still holds their titles. So the per-conversation
    rules can be read over history too - as a reconstruction, which is said out
    loud, because it depends on the item rows not having moved since.

    Keyed off `deliveries`, not off `sent_digests`. The record of attempts is
    younger than the deliveries, so 82 of the 92 delivered conversations have no
    row there; driving the check off the younger table would have reported them
    as clean without looking at them.

    One line per cluster, the way the digest writes it. Without that, every
    clustered story would look like a conversation repeating itself.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(
        timespec="seconds")
    with store.connect() as conn:
        rows = list(conn.execute(
            """SELECT d.url AS conv, d.org, d.sent_at, i.title, i.url,
                      COALESCE(i.cluster_id, i.id) AS cid
                 FROM deliveries d JOIN items i ON i.id = d.item_id
                WHERE d.url IS NOT NULL AND d.sent_at >= ?
                ORDER BY d.sent_at""", (cutoff,)))
    out: dict[str, dict] = {}
    for r in rows:
        c = out.setdefault(r["conv"], {
            "attempted_at": r["sent_at"], "org": r["org"],
            "slug": r["org"], "url": r["conv"], "by_cluster": {}})
        c["by_cluster"].setdefault(r["cid"], {
            "title": r["title"] or "", "norm": dedup.norm_title(r["title"]),
            "url": r["url"] or ""})
    for c in out.values():
        c["entries"] = list(c.pop("by_cluster").values())
    return out


def _within(convs: list[dict]) -> list[dict]:
    """The same line twice inside one conversation. Nothing explains this one."""
    bad = []
    for c in convs:
        seen: dict[str, int] = defaultdict(int)
        for e in c["entries"]:
            if e["url"]:
                seen[f"url:{dedup.canonical_url(e['url'])}"] += 1
            if len(e["norm"]) >= MIN_TITLE:
                seen[f"title:{e['norm']}"] += 1
        for k, n in seen.items():
            if n > 1:
                bad.append({"since": c["attempted_at"],
                            "text": f"{c['slug']}（{c['attempted_at'][:16]}）"
                                    f"に {n} 回: {k[:90]}"})
    return bad


def _across(convs: list[dict]) -> list[dict]:
    """The same line in two conversations.

    A company with more stories than fit takes several numbered conversations,
    and those are a partition: part 2 holds what part 1 left. So an item in two
    of them is a split that lost count, not a company with a lot of news.
    """
    where: dict[str, list[dict]] = defaultdict(list)
    for c in convs:
        for e in c["entries"]:
            # Both keys, not the stronger one: a site that serves one post at
            # two URLs disagrees on the URL key, and only the title catches it.
            keys = []
            if e["url"]:
                keys.append(f"url:{dedup.canonical_url(e['url'])}")
            if len(e["norm"]) >= MIN_TITLE:
                keys.append(f"title:{e['norm']}")
            for key in keys:
                where[key].append(c)
    bad = []
    for key, cs in where.items():
        slugs = sorted({c["slug"] for c in cs})
        if len(slugs) > 1:
            days = sorted({c["attempted_at"][:10] for c in cs})
            bad.append({"since": max(c["attempted_at"] for c in cs),
                        "text": f"{'、'.join(slugs)}（{'、'.join(days)}）: {key[:90]}"})
    return bad



def _clusters(days: int) -> list[dict]:
    """A subject delivered in two different sends.

    Read off `deliveries` rather than the prompts, because this is the one path
    whose evidence is a date: the second send is correct in isolation and wrong
    only next to the first. One cluster with members marked at two distinct
    times is the story having gone out twice.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(
        timespec="seconds")
    with store.connect() as conn:
        rows = list(conn.execute(
            """SELECT COALESCE(i.cluster_id, i.id) AS cid, i.title,
                      MIN(d.sent_at) AS first, MAX(d.sent_at) AS last,
                      COUNT(DISTINCT substr(d.sent_at, 1, 13)) AS sends
                 FROM deliveries d JOIN items i ON i.id = d.item_id
                WHERE d.sent_at >= ?
                GROUP BY cid HAVING sends > 1""", (cutoff,)))
    return [{"since": r["last"],
             "text": (f"{r['title'][:60]} を {r['sends']} 回"
                      f"（{r['first'][:16]} 〜 {r['last'][:16]}）")} for r in rows]


# Each rule is (name, what it means when it fires). The text says which guard
# broke, because a rule name alone sends the reader back into this file.
RULES = (
    ("1会話の中で重複", "同じ行が1つの会話に二度入っている。"
     " digest の組み立てか分割が数え損なっている"),
    ("会話をまたいで重複", "同じ行が別の会話に入っている。"
     " 分割は分配なので重なってはいけない。cap / _cap_sources を見る"),
    ("同じ話が別の回に再送", "配信済みの話が新しい代表を得て出ていった。"
     " digest の cluster_id 照合が効いていない"),
)


def check(days: int = 7, quiet: bool = False, since: str = GUARD_SINCE) -> dict:
    """Count repeats in what was sent. Returns only the rules firing after `since`."""
    sent = _sent(days)
    rebuilt = _reconstructed(days)
    # One list of conversations, each read the best way it can be: the recorded
    # text where there is one, the reconstruction otherwise. A conversation with
    # neither is counted as unchecked and never as clean.
    by_url = {c["url"]: c for c in sent if c["url"]}
    convs: list[dict] = []
    unchecked: list[dict] = []
    read_text = 0
    for url, rc in rebuilt.items():
        c = by_url.get(url)
        if c and c["prompt"]:
            convs.append(dict(c, entries=_entries(c["prompt"])))
            read_text += 1
        else:
            convs.append(dict(rc, slug=(c or rc)["slug"]))
    for c in sent:
        if c["url"] in rebuilt:
            continue
        if c["prompt"]:
            convs.append(dict(c, entries=_entries(c["prompt"])))
            read_text += 1
        else:
            unchecked.append(c)
    found = {
        "1会話の中で重複": _within(convs),
        "会話をまたいで重複": _across(convs),
        "同じ話が別の回に再送": _clusters(days),
    }
    live = {k: [h for h in v if h["since"] >= since] for k, v in found.items()}
    old_ = {k: [h for h in v if h["since"] < since] for k, v in found.items()}
    bad = {k: v for k, v in live.items() if v}
    if not quiet:
        lines = sum(len(c["entries"]) for c in convs)
        print(f"重複の監視（直近 {days} 日 / 守りが入ったのは {since[:16]}）")
        total = len(convs) + len(unchecked)
        print(f"  検査した会話 {len(convs)}/{total} 本 / {lines} 行"
              f"（本文 {read_text} 本、記録から復元 {len(convs) - read_text} 本）")
        if unchecked:
            # Said out loud every time. These rows are not evidence of anything,
            # and a count that quietly leaves them out reads as a pass.
            print(f"  本文も記録も無い会話 {len(unchecked)} 本は検査できていない"
                  f"（{unchecked[0]['attempted_at'][:16]} 〜"
                  f" {unchecked[-1]['attempted_at'][:16]}）")
        for name, why in RULES:
            hits, before = live[name], old_[name]
            mark = f"違反 {len(hits)} 件" if hits else "なし"
            if before:
                mark += f"（守りが入る前に {len(before)} 件）"
            print(f"  {name:22s} {mark}")
            for h in hits[:8]:
                print(f"      {h['text']}")
            if len(hits) > 8:
                print(f"      ほか {len(hits) - 8} 件")
            if hits:
                print(f"      → {why}")
        if bad:
            print(f"違反 {sum(len(v) for v in bad.values())} 件 / {len(bad)} 規則")
        elif convs:
            print("重複なし。送った会話の中に同じ行は一度も出ていない")
        else:
            print("判定できない。検査できる会話がまだ無い")
    return bad
