"""Did the conversation actually reach the server, or only the browser?

`dupcheck` asks whether anything arrived twice. This asks the prior question,
which turned out to be the one that was not being asked: whether it arrived at
all.

ChatGPT gives a new conversation a client-side id before the server has the
message - `WEB:` once, `local-chatgpt:` now - and swaps it for a real one when
the send is accepted. `chatgpt.py` has always read that as the signal, and it
matched the literal `/c/WEB:`. The prefix changed, the match stopped matching,
and every send reported `no_reply`, which means "taken, answer not here yet". So
33 items were written to `deliveries` under three conversations that never left
the browser, and because `deliveries` is what stops a resend, those items would
never have been sent again. The owner saw nothing and the record said sent.

The guard is fixed. This exists because the guard was fixed once before, in the
same place, and went stale without a sound. A monitor that reads the stored URLs
does not care what the next prefix is called: a conversation id with a colon in
it is a client-side id, whatever word precedes the colon, and a server id has
never had one.

Three rules, each a different way the record can claim more than happened:

1. a stored URL that is a client-side id - the send did not reach the server
2. a delivery with no URL at all - the item is marked sent with nothing to point
   at, so there is no way to check it and no way to read it
3. a conversation recorded as attempted and never closed - the send died in the
   middle, which is fine, but it should not stay that way for days

Reads the database and nothing else. No API call, no page fetch.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import store

# A conversation id the client invented. The colon is the invariant; the word in
# front of it is not. Kept here rather than imported from `chatgpt` so this can
# run without the delivery module and its browser dependency.
LOCAL_ID = re.compile(r"/c/[^/?#]*(?::|%3A)", re.I)
# How long an attempt may sit unclosed before it is a stuck record rather than a
# send in progress. One conversation takes minutes.
STALE_HOURS = 6


def _rows(days: int) -> tuple[list[dict], list[dict]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(
        timespec="seconds")
    with store.connect() as conn:
        sent = [dict(r) for r in conn.execute(
            "SELECT attempted_at, org, slug, n_items, state, url FROM sent_digests"
            " WHERE attempted_at >= ? ORDER BY attempted_at", (cutoff,))]
        deliv = [dict(r) for r in conn.execute(
            "SELECT sent_at, org, url, COUNT(*) AS n FROM deliveries"
            " WHERE sent_at >= ? GROUP BY url, org ORDER BY sent_at", (cutoff,))]
    return sent, deliv


def _local(sent: list[dict], deliv: list[dict]) -> list[dict]:
    """A stored URL that never became a server id."""
    out = []
    for r in sent:
        if r["url"] and LOCAL_ID.search(r["url"]):
            out.append({"since": r["attempted_at"],
                        "text": f"{r['slug']}（{r['attempted_at'][:16]}・{r['state']}）"
                                f" {r['url'][:78]}"})
    for r in deliv:
        if r["url"] and LOCAL_ID.search(r["url"]):
            out.append({"since": r["sent_at"],
                        "text": f"{r['org']} の {r['n']} 件が"
                                f"（{r['sent_at'][:16]}）{r['url'][:78]}"})
    return out


def _urlless(deliv: list[dict]) -> list[dict]:
    """Marked sent with nothing to point at."""
    return [{"since": r["sent_at"],
             "text": f"{r['org']} の {r['n']} 件（{r['sent_at'][:16]}）に会話の URL が無い"}
            for r in deliv if not r["url"]]


def _stuck(sent: list[dict]) -> list[dict]:
    """An attempt that was opened and never closed."""
    edge = (datetime.now(timezone.utc) - timedelta(hours=STALE_HOURS)).isoformat(
        timespec="seconds")
    return [{"since": r["attempted_at"],
             "text": f"{r['slug']}（{r['attempted_at'][:16]}）が attempted のまま"}
            for r in sent if r["state"] == "attempted" and r["attempted_at"] < edge]


RULES = (
    ("サーバに渡っていない会話", "会話 id がクライアント側の仮 id のまま。"
     " 送信は画面までしか届いていない。chatgpt.LOCAL_ID を見る"),
    ("URL の無い配信記録", "送信済みにしたのに指す先が無い。"
     " 確認もできず読むこともできない"),
    ("開いたまま閉じていない送信", "送信が途中で死んだ記録。"
     " 残っていると同じ内容の再送が指紋で止まる"),
)


def check(days: int = 7, quiet: bool = False) -> dict:
    """Count records that claim more than happened. Returns the rules that fired."""
    sent, deliv = _rows(days)
    found = {
        "サーバに渡っていない会話": _local(sent, deliv),
        "URL の無い配信記録": _urlless(deliv),
        "開いたまま閉じていない送信": _stuck(sent),
    }
    bad = {k: v for k, v in found.items() if v}
    if not quiet:
        print(f"配信の確認（直近 {days} 日）")
        print(f"  送信の記録 {len(sent)} 本 / 配信の記録 {len(deliv)} 組")
        for name, why in RULES:
            hits = found[name]
            print(f"  {name:22s} {f'違反 {len(hits)} 件' if hits else 'なし'}")
            for h in hits[:8]:
                print(f"      {h['text']}")
            if len(hits) > 8:
                print(f"      ほか {len(hits) - 8} 件")
            if hits:
                print(f"      → {why}")
        if bad:
            print(f"違反 {sum(len(v) for v in bad.values())} 件 / {len(bad)} 規則")
            # The repair is the same in every case and it is not automatic: the
            # items must go back, and only someone who can see the account knows
            # whether the conversation is really absent.
            print("  記録を消せば項目は送信対象に戻る。"
                  "消す前に、会話が本当に無いことを画面で確かめる")
        elif sent or deliv:
            print("すべての会話がサーバに渡っていて、指す先がある")
        else:
            print("判定できない。記録がまだ無い")
    return bad
