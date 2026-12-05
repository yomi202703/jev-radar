"""The Jev question set. This is the routing rule — it replaces the old KEEP/DROP regexes.

Routing is per item CONTENT: a news article, a blog post and a forum thread
about the same result all land in the same topic bucket.

Bump VERSION whenever a question changes; verdicts are keyed by it, so a bump
re-judges the corpus instead of silently mixing two rule sets.

Removing a question is the one change that does not need a bump: the answers to
the questions that remain are the same answers they were. v3 was left standing
when the novelty question was dropped on 2026-09-22, so v3 rows differ in
whether they carry a novelty answer at all - which row has one is in the stored
`answers`, and the column is still there to be read.
"""
from __future__ import annotations

from functools import cache

VERSION = "v3"
MODEL = "jev-latest"

# Two questions since 2026-09-29. topic, depth and hands_on were asked here
# until then and were dropped by the owner's decision. Measured on 32,479 calls,
# a call costs about 1,485 tokens fixed plus 0.22 per state character, so the
# number of questions, not their wording, is what is paid for. None of the
# three decided anything:
# - topic (a 12-way choice) was superseded on 2026-09-28 by the subject judge in
#   `topics.py`, and only the dashboard read it. The dashboard was removed the
#   same day ("ダッシュボードを私は全く見てない").
# - depth and hands_on only ordered what passed the gate. Nothing is cut by that
#   order - every passing item is delivered - and the owner reads all of it
#   ("どうせ全部読む"). Dropping both kept 78% of each subject's first ten.
# Their columns stay in `verdicts` as a record of what was judged under them.
# Removing a question does not bump VERSION (see the docstring). Whether
# relevance and noise answer the same when asked alone was not measured before
# the change; the per-source pass rate before and after it is the check.

@cache
def questions() -> dict:
    from typesafe_sdk import Noul

    return {
        "relevance": Noul(
            instructions=(
                "この項目は AI・機械学習の研究またはエンジニアリングに実質的に関係する。"
                "単に AI という語が出てくるだけの雑談や、AI 製品を使った感想の羅列は含まない。"
            ),
        ),
        "noise": Noul(
            instructions=(
                "この項目は技術的な実質を持たない。"
                "宣伝、アフィリエイト、アカウントや API 枠の売買・転売、無料配布や割引の告知、"
                "中身のない煽り・ポエム・求人スパム・政治的な言い争いはすべてこれに当たる。"
            ),
        ),
    }


def priority(relevance: float, noise: float) -> float:
    """Order of what passed: relevance, vetoed by noise.

    The depth and first-hand weights went with their questions on 2026-09-29.
    Novelty and surprise were taken out before that for asking "is this new"
    twice over (novelty's per-source means were "is this a paper" under
    another name).
    """
    return round(max(0.0, min(1.0, relevance * (1.0 - noise))), 4)
