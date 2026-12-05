"""One question per poster: is this an automated repost?

One moderator bot accounted for 116 of the items that passed the reading gate
under Anthropic, and they were not sitting at the bottom: they scored 0.64 to
0.72, because the bodies genuinely carry method and code. What is wrong is that
each is another poster's post, reformatted, so the conversation reads the same
work twice and the second reading is the machine's summary of the first. A
reformat shares almost no wording with its source, so clustering misses it.

The cheap way to fix it would have been to reword `noise` - it lists ads,
resale and ragebait, and says nothing about automated reposting. That rekeys
every verdict in the corpus: about 4600 items and a dollar. The unit is wrong,
though, not just the price. Whether a post is an automated repost is a fact
about who posted it, and there are seven posters with ten or more passing items
in the whole corpus. So the question is asked about the poster, once, and
`taxonomy.VERSION` never moves.

What this does NOT decide: whether the writing is any good. It used to leave a
poster Jev called automated on the dashboard and out of the delivery only. Since
2026-09-28 the owner wants them gone entirely: their new posts are not stored,
their stored ones are not judged, and neither the dashboard nor the digest
shows them. See `store.upsert_items`.
"""
from __future__ import annotations

from typesafe_sdk import Noul, TypeSafeClient, TypeSafeError

from . import events, store, taxonomy
from .paths import load_env

# Below this many passing items a poster is not worth a question: a handful of
# posts is not a pattern, and the item verdicts already cover them.
MIN_ITEMS = 10
# How many of a poster's titles to show. The pattern, if there is one, is in the
# first few; this is generous so that a poster who varies is seen to vary.
TITLES = 25

# `org_blogs` is left out, and not out of caution: its `author` is the
# organization whose blog it is - "NVIDIA", "Epoch AI". That does not answer
# "who posted this in a forum", it answers "whose place is this", and a
# publisher putting its own work in its own place is the opposite of a repost.
SKIP_SOURCES = ("org_blogs",)

QUESTION = (
    "この投稿者は、自分以外の投稿や記事を定型の書式に整形して再投稿することを"
    "繰り返している自動投稿者である。題名の付け方・書式・体裁が機械的に揃っていることが根拠。"
    "自分の書いたものを投稿している人、話題が多岐にわたる人、"
    "書式がばらついている人は当たらない。"
)


def judge(min_items: int = MIN_ITEMS, recheck: bool = False) -> dict:
    """Ask about every poster past the floor that has not been asked yet."""
    store.init()
    known = {} if recheck else {
        (a, s) for a, s in _judged()}
    rows = [r for r in store.prolific_authors(min_items)
            if r["source"] not in SKIP_SOURCES
            and (recheck or (r["author"], r["source"]) not in known)]
    if not rows:
        print("authors: 聞く相手がいない")
        return {"judged": 0, "automated": 0}
    print(f"authors: {len(rows)} 名に聞く（判定を通った投稿 {min_items} 件以上）")
    load_env()
    client = TypeSafeClient()
    judged = flagged = 0
    try:
        for r in rows:
            author, source, n = r["author"], r["source"], r["n"]
            titles = store.author_titles(author, source, TITLES)
            state = (f"{source} の投稿者「{author}」による投稿 {n} 件の題名（新しい順）:\n"
                     + "\n".join(f"- {t}" for t in titles))
            try:
                resp = client.system_one(
                    state=state,
                    questions={"automated": Noul(instructions=QUESTION)},
                    model=taxonomy.MODEL)
            except TypeSafeError as exc:
                print(f"  {author}: 判定できない（{type(exc).__name__}）")
                continue
            v = float(resp.answers["automated"].noul)
            store.save_author_verdict(author, source, resp.model, v, n)
            judged += 1
            hit = v >= store.AUTOMATED_FLOOR
            flagged += hit
            events.emit("verdict", phase="authors", model=resp.model,
                        title=f"{source}:{author}",
                        input_tokens=resp.usage.input_tokens,
                        answers={"automated": round(v, 3), "n": n})
            print(f"  {n:4d} {source:10s} {author[:34]:34s} "
                  f"{'自動投稿' if hit else 'ふつうの投稿者'} {v:.2f}")
    finally:
        close = getattr(client, "close", None)
        if close:
            close()
    print(f"判定 {judged} 名 / 自動投稿 {flagged} 名。配信から外れる（ダッシュボードには残る）")
    return {"judged": judged, "automated": flagged}


def _judged() -> list[tuple[str, str]]:
    with store.connect() as conn:
        return [(r["author"], r["source"]) for r in conn.execute(
            "SELECT author, source FROM author_verdicts")]
