"""The questions sent to Jev for newly classified radar items."""
from __future__ import annotations

from functools import cache

VERSION = "v4"
# Keep prior verdicts without running the model again or changing old scores.
LEGACY_VERSIONS = ("v3",)
MODEL = "jev-latest"


@cache
def questions() -> dict:
    from typesafe_sdk import Noul

    return {
        "relevance": Noul(
            instructions="この項目は AI・機械学習の研究またはエンジニアリングに実質的に関係する。",
        ),
    }


def priority(relevance: float) -> float:
    """New verdicts are ranked by relevance alone."""
    return round(max(0.0, min(1.0, relevance)), 4)
