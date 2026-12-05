"""One subject, one day, one prompt.

Since 2026-09-28 a conversation is a subject from `radar/topics.py` - agent
control, inference systems, robotics, UI/UX - not a company. The company split
could not be read as one story (a model release, a workflow post and a paper
that merely used Claude all landed under Anthropic), and it sent nothing no
rostered company stood behind: 392 of 815 gate-passing items in one measured
day. `topics.py` has how the list was settled and what it scored.

`showcase` became the `made_with_ai` subject and the tips conversation is gone,
so neither has its own route here any more.

What follows is the history of the company axis, kept because the reasons for
the window, the dedup and the per-conversation cap still hold.


The dashboard is a place to look; this is a thing that arrives. Twice a day it
takes the stories judged today, splits them by the company they are about, and
writes one prompt per company - the day's updates for that company, in one
block, ready to be dropped into a fresh ChatGPT conversation where the reading
continues as a conversation rather than a list.

The split was Jev's, not a keyword's: a per-item company question (since
removed) said which company each item was about, judged against the roster. What this
module adds is the day window, the ordering, and the wording of the prompt.

No bucket is sent. `community`, `university_other` and `other_org` all stay on
the dashboard, and only companies the roster names get a conversation - plus
one group that is not a company at all, `showcase`, cut out of `community` by
the axes the items already carry. See `_is_showcase` in history for why that one was a
subject and a bucket is not.

`community` was always out: posts no organization stands behind - somebody's
own tool, somebody's own question, an independent author's paper. The other two
were in until 2026-09-24, on the argument that a university and an unrostered
company are organizations whose work this follows. What that argument missed is
the size. One day's window held 557 items under `university_other` and 110
under `other_org`, against 158 for the largest named company. At 40 to a
conversation the academic bucket alone took 14 conversations a day, and the
owner's answer to seeing them was that they should not be sent.

A bucket is not a subject. A conversation headed by a company can be asked
follow-up questions about that company; one headed "universities and public
bodies" cannot be asked anything, because the only thing its contents have in
common is that the roster does not name them. The dashboard is the right place
to read those, and `--buckets` is there for a pass that wants them anyway.

Nothing is sent twice. `deliveries` records each item that went out, and it is
written only after the conversation carrying it was accepted, so a refused one
comes back next time. That is what lets the window stay a day wide while the
delivery runs twice within it: the window answers what is recent, the table
answers what has already gone.

An automated reposter is left out, by poster rather than by post.
`radar/authors.py` has the measurement and the reasoning.

Nothing is truncated. A company with more stories than fit in one conversation
gets a second and a third, numbered, rather than losing the tail; the cap is
the size of one conversation, not a limit on what is worth sending.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

from . import store, taxonomy, topics
from .collect import ITEM_SOURCES

# Ordinary reading, not a screening: the same gate the dashboard applies before
# anything is shown at all.
MIN_RELEVANCE = 0.30
MAX_NOISE = 0.70
# Items in one conversation. Past this the company gets another conversation;
# nothing is dropped.
#
# It was 15, then 40, and is now 10. The jump to 40 was the wrong fix for a real
# problem: at 15 one pass silently threw away 586 of 792 stories. What was
# missing then was the split into numbered parts, which arrived later - so
# raising the ceiling bought what the split now buys for free, and left 40 items
# arriving as one wall of text. With the split in place nothing is dropped at 10.
#
# Off since 2026-10-07 (owner: "10件制約解除"), once the filters of that day
# brought a day down to about 90 items: a company's posts arrive in
# one conversation whatever their number. `--per-conversation` still splits.
PER_ORG_CAP: int | None = None
# Entries carry title, link and where they came from, not the abstract or the
# first lines: ChatGPT opens the link itself ("リンクだけで十分", 2026-10-07).
# Cases keep CASE_BODY_CHARS: they are read for how the work was done.
DAILY_BODY_CHARS = 0
# Conversations opened in one pass. Off, and it stays off: the cap the owner
# asked for is the one above - at most ten items in a conversation - and nothing
# else. Capping the number of conversations was my own addition and it was wrong
# in a way that hid itself: whatever did not fit was not marked delivered, so it
# looked like a deferral, but the window moves and the leftovers age out instead
# of arriving. Measured while it was on: Anthropic held 72 stories, one pass
# carried the best 10, and 371 items that had passed the reading gate expired
# unsent. `--max` is still there for a one-off.
MAX_CONVERSATIONS: int | None = None

# Items one source may contribute to a single pass. Off by default.
# Turn it on with --source-cap when a single source is drowning a pass.
SOURCE_CAP: int | None = None

# What the conversation is for, said once at the top. Everything below it is
# the day's material; nothing here tells the model what to conclude.
#
# It used to open with "重複を排して". That was asking the reader to redo work
# already done: `dedup.py` joins items that are literally the same thing and
# `link.py` puts every remaining candidate pair to Jev, so what arrives is one
# line per event with its other sources listed under it. Asking twice does not
# make it cleaner - it invites a second, unrecorded merge over material that
# was already merged, by a reader who cannot see which rows were siblings.
INSTRUCTION = (
    "以下は「{label}」の分野の本日（{date}）の更新を、私のニュースレーダーが集めたものです。"
    "何が起きたかをまとめ、私が読むべき順と、その理由を教えてください。"
    "このあとこの会話で、この分野について続けて質問します。"
)
# A company's own posts arrive as that company's conversation (topics.judge_org),
# not under a subject: its posts relate to each other, and unrelated items in
# one conversation weaken the answer (owner, 2026-09-29).
ORG_INSTRUCTION = (
    "以下は{label}が本日（{date}）までに出した発表・記事と、{label}の人が著者にいる論文を、私のニュースレーダーが集めたものです。"
    "何が発表されたかをまとめ、そこから{label}が何を狙っているかを読み取り、私が読むべき順と、その理由を教えてください。"
    "このあとこの会話で、この組織の発表について続けて質問します。"
)
ORG_KEY = "company:"
# Case studies (topics.judge_cases) go out once a week, one conversation per
# domain, so each holds several cases to compare. The instruction asks for the
# pattern that carries to other domains: the owner collects cases to build
# knowledge across fields (2026-09-29), and works from applications back to the
# principle. ChatGPT answers it, so it costs no Jev.
CASE_INSTRUCTION = (
    "以下は、この1週間に私のニュースレーダーが集めた「{label}」の領域で AI を実際に使った事例です。"
    "事例ごとに、何のために、何をどう作り・運用し、何が変わったか（数字があれば数字）を整理してください。"
    "そのうえで、この領域に限らず他の領域にも移せる型（設計、評価の仕方、人の関わり方、展開のしかた、失敗の避け方）を挙げ、"
    "私が元の資料を読むべき順とその理由を教えてください。"
    "効果の数字が事例を出した組織や AI の提供者自身の申告にとどまるものは、そう明記してください。"
    "このあとこの会話で続けて質問します。"
)
# Local weekday of the pass that carries them (Monday is 0): the Sunday 07:30
# run. The window is two weeks, so a missed Sunday is picked up by the next one;
# what was delivered is excluded either way.
CASE_WEEKDAY = 6
CASE_HOURS = 14 * 24
# Cases are read for how they were done, which is past the first lines.
CASE_BODY_CHARS = 1500
# Asked of one subject only. The owner learns a field from its applications
# and works back to the theory, not from textbooks (2026-09-29), so the UI/UX
# conversation is asked to do that walk back: which finding of perception or
# cognition a design rests on, and where it was first shown. ChatGPT answers it,
# so it costs no Jev.
SUBJECT_INSTRUCTION = {
    "interaction_design": (
        "\n注目すべき項目では、その設計判断が知覚・注意・記憶・意思決定などの"
        "どの認知科学・HCIの知見に支えられているかを挙げ、"
        "その知見を最初に示した研究（著者・年）もわかる範囲で添えてください。"
        "確信がない出典は書かないでください。"
    ),
}

# Sources with a wider window to cover the daily collection cycle.
DAILY_SOURCES = ("org_blogs", "theinformation", "ux_blogs", "hf_trending")
# How far back those sources are read. Wide enough to cover one publishing cycle
# plus the fetch lag, which means an item can appear on two consecutive days
# when the run drifts across the boundary; the delivered-items check already
# stops it being sent twice.
DAILY_HOURS = 36

# Sources read by when they were collected rather than by when they were posted.
#
# `org_blogs`: all 166 items are stamped exactly 00:00:00, because the feeds give
# a date and no time. So the hour is invented, and every window on it carries up
# to 24 hours of error - "36 hours" means somewhere between 12 and 36 depending on
# what time of day the post actually went up. Widening the window does not touch
# that; the error is independent of the width.
#
# There is no collection delay to speak of, which took separating out. The
# all-time median lag reads 46.5h and the mean 41.4h, and neither is a delay: the
# first run pulled each feed's backlog (44 of that day's 52 items were 2+ days
# old, one-time), and the clock starts at an invented midnight. Since the pipeline
# settled the median is 22.5h, which is exactly midnight to the 22:30 fetch - the
# post is collected on its own publication date. 41 of 57 items are same-day.
#
# `theinformation`: real timestamps, and the lag figures quoted for it earlier
# (mean 42.5h, max 185h) were outliers - one article 58 days old in the feed drags
# the mean. Settled: median 22.5h, max 33.6h. So a 36-hour `posted_at` window
# would hold it, with 2.4 hours of slack. It is here for the slack, not for a lag:
# read by collection time it arrives with the daily run whatever hour it was
# published, and neither source is urgent.
#
# Taken out on 2026-09-28. The publisher's feed is now polled hourly (see
# `fetch_theinformation_feed`), so an article is collected within the hour it is
# posted and `posted_at` is both real and prompt - the slack argument is gone.
# And read by collection time, the feed's first pass would have sent its whole
# three-day backlog as today's news: 10 unseen articles, 8 of them from 9/24-25.
# On `posted_at` with the 36-hour reach in DAILY_SOURCES, only the fresh ones go.
#
# hf_trending: a model is stamped with when it was created, and it may trend
# weeks later; an item is new only once, so it goes out in the pass after it
# first trends.
FETCH_WINDOWED = ("org_blogs", "ux_blogs", "hf_trending", "cases")

# Collection time says when the radar first saw a post, not when it was written.
# The first read of a newly added feed returns its last `feeds.RECENT_DAYS` of
# posts, and on collection time alone all of them went out as that day's news:
# 31 of the 50 ux_blogs items delivered 9/22-9/29 were up to 10 days old, every
# one from its feed's first read. So these sources also need a publication date
# inside PUBLISHED_HOURS. 72 rather than 24: feed dates carry no time (stamped
# 00:00), and the daily fetch runs up to a day after that; the oldest org_blogs
# item sent in steady state was 53 hours old.
PUBLISHED_HOURS = 72
PUBLISHED_WINDOWED = ("org_blogs", "ux_blogs")

# A morning the machine was off sends nothing, and the next morning's window
# used to start 36 hours back, so what was collected in between never went out:
# 48 items on 10/9-10/10 and again on 10/14-10/15 (owner: "PCおちてた"). The
# scheduled delivery now reaches back to the last one instead, less a margin
# for what was collected while that one was sending (owner, 2026-10-15). Items
# already sent are excluded either way. Capped, so a week away does not arrive
# as one flood.
CATCH_UP_MARGIN_H = 3
CATCH_UP_MAX_H = 7 * 24


def catch_up_hours(hours: int) -> int:
    """`hours`, widened to reach back to the last delivery when that is further."""
    with store.connect() as conn:
        last = conn.execute("SELECT MAX(sent_at) FROM deliveries").fetchone()[0]
    if not last:
        return hours
    gap = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() / 3600
    return max(hours, min(CATCH_UP_MAX_H, int(gap) + 1 + CATCH_UP_MARGIN_H))


def _rows(hours: int, resend: bool = False, *,
          conn: sqlite3.Connection | None = None, fixed_window: bool = False,
          now: datetime | None = None) -> list[dict]:
    # An archive supplies a read-only connection and one window for every source.
    now = now if now is not None else datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    daily_cutoff = (now - timedelta(hours=max(hours, DAILY_HOURS))).isoformat(
        timespec="seconds")
    daily = ",".join("?" * len(DAILY_SOURCES))
    sources = ",".join("?" * len(ITEM_SOURCES))
    fetchw = ",".join("?" * len(FETCH_WINDOWED))
    exempt = ",".join("?" * len(topics.GATE_EXEMPT + topics.CASE_SOURCES))
    cases = ",".join("?" * len(topics.CASE_SOURCES))
    pubw = ",".join("?" * len(PUBLISHED_WINDOWED))
    published_cutoff = (now - timedelta(hours=PUBLISHED_HOURS)).isoformat(timespec="seconds")
    case_cutoff = (now - timedelta(hours=CASE_HOURS)).isoformat(timespec="seconds")
    if fixed_window:
        daily_cutoff = case_cutoff = cutoff
        published_cutoff = ""  # A fetch is sufficient inside the archive window.
    with (store.connect() if conn is None else nullcontext(conn)) as db:
        return [dict(r) for r in db.execute(
            # Filtered here rather than in SQL: the shape is a pattern on the
            # whole title, and LIKE cannot say "and nothing else".
            f"""SELECT i.id, i.source, i.url, i.title, i.body, i.posted_at,
                      i.cluster_id, i.metrics,
                      v.topic, v.relevance, v.noise, v.depth,
                      v.hands_on, v.priority,
                      -- The subject this item is sent under; see topics.py.
                      -- NULL when not judged yet, and then it is not sent.
                      tv.topic AS subject
               FROM items i
               JOIN verdicts v ON v.item_id = i.id AND v.taxonomy = ?
               LEFT JOIN topic_verdicts tv ON tv.item_id = i.id AND tv.version = ?
               WHERE i.posted_at IS NOT NULL
                 AND i.source IN ({sources})
                 -- Posters Jev called automated reposters. Their item verdicts
                 -- stand and the dashboard still shows them; what they are kept
                 -- out of is the thing that arrives. See radar/authors.py.
                 AND NOT EXISTS (
                     SELECT 1 FROM author_verdicts a
                      WHERE a.author = i.author AND a.source = i.source
                        AND a.automated >= ?)
                 -- Which timestamp the window is measured on is per source;
                 -- see FETCH_WINDOWED. How far back it reaches is per source
                 -- too. Two independent choices, so two CASEs.
                 AND (CASE WHEN i.source IN ({fetchw}) THEN i.fetched_at
                           ELSE i.posted_at END)
                     >= CASE WHEN i.source IN ({cases}) THEN ?
                             WHEN i.source IN ({daily}) THEN ? ELSE ? END
                 -- And not a backlog read for the first time; see PUBLISHED_HOURS.
                 AND (i.source NOT IN ({pubw}) OR i.posted_at >= ?)
                 -- UI/UX is wanted with or without AI, so an item the
                 -- relevance question turned away comes through when
                 -- topics.judge_ux filed it there. See topics.py.
                 --
                 -- A company's own posts and the case sources skip that gate
                 -- (topics.GATE_EXEMPT, topics.CASE_SOURCES): judge_org and
                 -- judge_cases decide for them instead. A company marked
                 -- `ai_only` in the roster does not skip it: most of what it
                 -- posts is not about AI (org_blogs.fetch_org_blogs).
                 AND (((v.relevance >= ? OR tv.topic = 'interaction_design')
                       AND v.noise <= ?)
                      OR (i.source IN ({exempt})
                          AND COALESCE(json_extract(i.metrics, '$.ai_only'), 0) = 0))
                 -- The freshness floor used to sit here, on every row, and it
                 -- emptied the digest. Measured over one 24-hour window: 3441
                 -- items collected, 621 past the relevance and noise gate, and
                 -- 47 left after this. Seven conversations went out carrying one
                 -- item each, and the owner's report was that nothing arrived.
                 --
                 -- The reasoning for putting it here was that restatements leak
                 -- out of the tips conversation - a workflow post about Claude
                 -- Code is filed under Anthropic - and that is true. But the
                 -- instruction was about the tips conversation, and a company
                 -- announcement is not a restatement of standard advice, so
                 -- asking that question about it throws away the answer along
                 -- with the question. It is applied in `_key_for` now, to the
                 -- one conversation it was written for.
                 --
                 -- The leak is real and still open: a post about using a tool
                 -- is not news about the company that makes the tool, and that
                 -- is a routing question rather than a threshold one.
                 -- Not "has this item gone out" but "has this story gone out".
                 -- One cluster is one line, so a member collected after the
                 -- send is a new id on a subject already delivered, and the
                 -- per-item check lets it through as the new lead. Measured: 2
                 -- subjects went out on two consecutive days that way, both
                 -- with a single cluster behind them.
                 AND (? OR (i.id NOT IN (SELECT item_id FROM deliveries)
                            AND COALESCE(i.cluster_id, i.id) NOT IN (
                                SELECT COALESCE(c.cluster_id, c.id)
                                  FROM deliveries dd JOIN items c ON c.id = dd.item_id)))
               ORDER BY v.priority DESC""",
            (taxonomy.VERSION, topics.version(), *ITEM_SOURCES, store.AUTOMATED_FLOOR,
             *FETCH_WINDOWED, *topics.CASE_SOURCES, case_cutoff,
             *DAILY_SOURCES, daily_cutoff, cutoff,
             *PUBLISHED_WINDOWED, published_cutoff,
             MIN_RELEVANCE, MAX_NOISE, *topics.GATE_EXEMPT, *topics.CASE_SOURCES,
             1 if resend else 0))]


def _stories(rows: list[dict]) -> list[dict]:
    """Collapse clusters so one event is one line, whoever reported it."""
    by_cluster: dict[str, list[dict]] = {}
    for r in rows:
        by_cluster.setdefault(r["cluster_id"] or r["id"], []).append(r)
    out = []
    for members in by_cluster.values():
        members.sort(key=lambda m: m["priority"] or 0, reverse=True)
        lead = dict(members[0])
        lead["sources"] = sorted({m["source"] for m in members})
        lead["also"] = [{"source": m["source"], "url": m["url"]} for m in members[1:]]
        # Every member, not just the one shown: a sibling left unmarked comes
        # back as its own story on the next pass and is read twice.
        lead["member_ids"] = [m["id"] for m in members]
        # The company whose own post is in the story, if any. It decides the
        # conversation even when a repost outranks the post as the lead.
        lead["own_org"] = next(
            ((json.loads(m["metrics"] or "{}") or {}).get("org")
             for m in members
             if m["source"] in topics.GATE_EXEMPT and m["subject"] == topics.ORG_TOPIC),
            None)
        out.append(lead)
    out.sort(key=lambda s: s["priority"] or 0, reverse=True)
    return out


def _entry(n: int, s: dict, body_chars: int = 600) -> str:
    body = (s["body"] or "").strip().replace("\n", " ")
    where = "・".join(s["sources"])
    if s.get("source") in topics.CASE_SOURCES:
        # "cases" says nothing; the collection or blog it came from does.
        where = (json.loads(s.get("metrics") or "{}") or {}).get("venue") or where
    lines = [f"{n}. {s['title']}",
             f"   {s['url']}",
             f"   {where}"]
    if body and body_chars:
        lines.append(f"   {body[:body_chars]}")
    return "\n".join(lines)


def build(hours: int = 24, per_conversation: int | None = PER_ORG_CAP,
          resend: bool = False, max_conversations: int | None = None,
          source_cap: int | None = SOURCE_CAP, cases: bool | None = None) -> list[dict]:
    """One dict per conversation to open, the busiest subject first.

    A subject with more than `per_conversation` stories takes several, numbered
    in the label. `other_research` and `drop` are never sent.

    Case conversations are built only when `cases` is true; None means "on the
    morning pass of CASE_WEEKDAY", which is what the scheduled runs rely on.
    """
    if cases is None:
        local = datetime.now().astimezone()
        cases = local.weekday() == CASE_WEEKDAY and local.hour < 12
    stories = _stories(_rows(hours, resend))
    unjudged = sum(1 for s in stories if not s.get("subject"))
    if unjudged:
        # Said, not hidden: these come back on the next pass once judged.
        print(f"  分野が未判定の {unjudged} 件は今回送らない（radar classify で判定される）")
    by_subject: dict[str, list[dict]] = {}
    for s in stories:
        s["_key"] = _key_for(s)
        if not cases and (s["_key"] or "").startswith(topics.CASE_PREFIX):
            s["_key"] = None  # kept for the weekly pass, not marked delivered
    for s in _cap_sources([s for s in stories if s["_key"]], source_cap):
        by_subject.setdefault(s["_key"], []).append(s)

    date = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    out = []
    for key, items in by_subject.items():
        company = key.startswith(ORG_KEY)
        name = key[len(ORG_KEY):] if company else topics.LABELS_JA.get(key, key)
        base = ("company-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
                if company else key.replace(":", "-"))
        parts = ([items[i:i + per_conversation]
                  for i in range(0, len(items), per_conversation)]
                 if per_conversation else [items])
        for n, part in enumerate(parts, 1):
            label = name if len(parts) == 1 else f"{name}（{n}/{len(parts)}）"
            case = key.startswith(topics.CASE_PREFIX)
            if company:
                head = ORG_INSTRUCTION.format(label=label, date=date)
            elif case:
                head = CASE_INSTRUCTION.format(label=label.removeprefix("事例："))
            else:
                head = (INSTRUCTION.format(label=label, date=date)
                        + SUBJECT_INSTRUCTION.get(key, ""))
            body = "\n\n".join(
                _entry(i, s, CASE_BODY_CHARS if case else DAILY_BODY_CHARS)
                for i, s in enumerate(part, 1))
            out.append({
                "org": key,
                # The slug names a file (`radar digest --out`), so a company's
                # name is reduced to what a Windows path takes.
                "slug": base if len(parts) == 1 else f"{base}-{n}",
                "label": label, "n": len(part), "bucket": False,
                "part": n, "parts": len(parts),
                "top": round(max(s["priority"] or 0 for s in part), 4),
                "stories": part,
                "prompt": f"{head}\n\n{body}",
            })
    out = _bundle(out, per_conversation, date)
    # A subject's parts stay together, the subject with the most first. The
    # bundles of small ones go last.
    size = {k: len(v) for k, v in by_subject.items()}
    out.sort(key=lambda d: (-size.get(d["org"], 0), d["org"], d["part"]))
    return cap(out, max_conversations)


# A subject or company with this many stories or fewer, and only one part, is
# carried in a shared conversation instead of opening its own. On 2026-09-30
# the morning pass opened 74 conversations and 28 of them held one or two
# items (21 companies, 7 subjects). Each is a separate visit to ChatGPT, one to
# five minutes apart, and that pass took nine hours. The owner's cap - at most
# PER_ORG_CAP items in a conversation - is kept: a bundle is split like any
# subject. Companies and subjects are bundled apart, so a company's posts still
# never share a conversation with unrelated subject items.
BUNDLE_MAX_N = 2
BUNDLES = {
    "company": ("bundle:companies", "その他の組織の発表",
                "以下は、本日（{date}）までに複数の組織が出した発表・記事・論文を、私のニュースレーダーが集めたものです"
                "（1組織あたり1〜2件なので、まとめて送っています）。組織ごとに何が発表されたか、何を狙っているかをまとめ、"
                "私が読むべき順と、その理由を教えてください。"),
    "subject": ("bundle:subjects", "その他の分野",
                "以下は、本日（{date}）の更新のうち、件数の少ない分野をまとめて、私のニュースレーダーが集めたものです。"
                "分野ごとに何が起きたかをまとめ、私が読むべき順と、その理由を教えてください。"),
}


def _bundle(out: list[dict], per_conversation: int | None, date: str) -> list[dict]:
    small = {"company": [], "subject": []}
    keep = []
    for d in out:
        kind = "company" if d["org"].startswith(ORG_KEY) else "subject"
        if (d["parts"] == 1 and d["n"] <= BUNDLE_MAX_N
                and not d["org"].startswith(topics.CASE_PREFIX)):
            small[kind].append(d)
        else:
            keep.append(d)
    for kind, convs in small.items():
        if len(convs) < 2:
            keep.extend(convs)     # one small conversation is not worth a bundle
            continue
        key, name, head = BUNDLES[kind]
        # Each entry names where it came from; a story from a conversation that
        # had its own head now shares one, so the label moves into the line.
        lines = []
        stories = []
        for d in convs:
            for s in d["stories"]:
                stories.append(s)
                lines.append((d["label"], s))
        # Split evenly: 31 lines go as 8/8/8/7, not 10/10/10/1.
        n_parts = -(-len(lines) // per_conversation) if per_conversation else 1
        size = -(-len(lines) // n_parts)
        parts = [lines[i:i + size] for i in range(0, len(lines), size)]
        for n, part in enumerate(parts, 1):
            label = name if len(parts) == 1 else f"{name}（{n}/{len(parts)}）"
            body = "\n\n".join(
                _entry(i, s, DAILY_BODY_CHARS).replace(f"{i}. ", f"{i}. 【{src}】", 1)
                for i, (src, s) in enumerate(part, 1))
            keep.append({
                "org": key, "slug": key.replace(":", "-") + ("" if len(parts) == 1 else f"-{n}"),
                "label": label, "n": len(part), "bucket": True,
                "part": n, "parts": len(parts),
                "top": round(max(s["priority"] or 0 for _, s in part), 4),
                "stories": [s for _, s in part],
                "prompt": head.format(date=date) + "\n\n" + body,
            })
    return keep


def cap(items: list[dict], limit: int | None = MAX_CONVERSATIONS) -> list[dict]:
    """Keep at most `limit` conversations. Off unless `--max` asks for it.

    Sessions are not rationed. When this was on it kept one part per subject per
    pass, which reads like a deferral and is not one: the pass that would carry
    part 2 is reading a window that has already moved past it.

    When there is a cut, the busiest subjects are kept.
    """
    if not limit:
        return items
    firsts = [d for d in items if d.get("part", 1) == 1]
    out = firsts[:limit]
    if len(out) < len(items):
        later = sum(d["n"] for d in items) - sum(d["n"] for d in out)
        print(f"  1回の上限 {limit} 会話。"
              f"{len(items) - len(out)} 会話 / {later} 件は送らない"
              f"（送信済みにはしないが、窓が進めば消える）")
    return out


def _key_for(s: dict) -> str | None:
    """Which conversation this story belongs in, or None for nowhere.

    Usage tips are dropped whatever their subject: the owner does not want them
    ("使い方のコツは拾わんでいいや", 2026-09-28). `drop` covers them. A separate
    tip verdict caught the rest until 2026-09-30, when the owner stopped it
    (50 items over 9/28-9/30 for 1,381 judgements).
    """
    subject = s.get("subject")
    # Ahead of the company route: agent and try-it posts are not sent even when it
    # is the company's own (owner, 2026-10-07).
    if subject in topics.NEVER_SENT:
        return None
    if s.get("own_org"):
        return ORG_KEY + s["own_org"]
    if not subject or subject in topics.NOT_SENT:
        return None
    return subject


def _cap_sources(stories: list[dict], limit: int | None) -> list[dict]:
    """Keep the highest-priority `limit` stories per source.

    Counted on stories, not items: a story is one thing that happened, and the
    cluster behind it may hold several items from the same source. Cutting by
    item would let one well-covered event eat the whole allowance.

    """
    if not limit:
        return stories
    kept: dict[str, int] = {}
    out, dropped = [], {}
    for s in sorted(stories, key=lambda s: -(s["priority"] or 0)):
        src = s["source"]
        if kept.get(src, 0) >= limit:
            dropped[src] = dropped.get(src, 0) + 1
            continue
        kept[src] = kept.get(src, 0) + 1
        out.append(s)
    for src, n in sorted(dropped.items(), key=lambda kv: -kv[1]):
        print(f"  {src}: 上位 {limit} 件だけ送る（{n} 件は次の回に戻る）")
    return out
