"""Run Jev over unjudged items and store one verdict per item.

Jev evaluates every question in a request in parallel, so the whole question set
costs one round trip per item. Items are fanned out concurrently; the published
limits are 1,200 req/min and 250k tok/s, so the semaphore below is the binding
constraint, not the service.
"""
from __future__ import annotations

import asyncio
import sqlite3
import time
from typing import Any

from typesafe_sdk import AsyncTypeSafeClient, TypeSafeError

from . import events, store, taxonomy
from .paths import load_env
from .store import Item

CONCURRENCY = 12


def _row_to_item(row: sqlite3.Row) -> Item:
    import json
    return Item(
        source=row["source"], source_id=row["source_id"], url=row["url"],
        title=row["title"], author=row["author"], body=row["body"],
        lang=row["lang"], posted_at=row["posted_at"],
        metrics=json.loads(row["metrics"] or "{}"),
    )


def _extract(resp: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    a = resp.answers
    relevance = float(a["relevance"].noul)
    noise = float(a["noise"].noul)
    fields = {
        "relevance": relevance,
        "noise": noise,
        "priority": taxonomy.priority(relevance, noise),
    }
    answers = {
        "usage": {"input_tokens": resp.usage.input_tokens,
                  "output_tokens": resp.usage.output_tokens},
    }
    return fields, answers


async def _judge_one(client: AsyncTypeSafeClient, sem: asyncio.Semaphore,
                     row: sqlite3.Row, stats: dict[str, int]) -> None:
    item = _row_to_item(row)
    async with sem:
        started = time.perf_counter()
        try:
            resp = await client.system_one(
                state=item.state_text(),
                questions=taxonomy.questions(),
                model=taxonomy.MODEL,
            )
        except TypeSafeError as exc:
            stats["failed"] += 1
            stats.setdefault("errors", [])  # type: ignore[arg-type]
            events.emit("error", phase="topic", source=item.source, item_id=item.id,
                        title=item.title[:160], error=f"{type(exc).__name__}: {exc}",
                        ms=round((time.perf_counter() - started) * 1000))
            print(f"  ! {item.source}/{item.source_id}: {type(exc).__name__}: {exc}")
            return
    fields, answers = _extract(resp)
    store.save_verdict(row["id"], resp.model, taxonomy.VERSION, fields, answers)
    stats["judged"] += 1
    stats["input_tokens"] += resp.usage.input_tokens
    events.emit("verdict", phase="topic", model=resp.model, source=item.source, item_id=item.id,
                title=item.title[:160], url=item.url,
                ms=round((time.perf_counter() - started) * 1000),
                input_tokens=resp.usage.input_tokens,
                answers=fields)


async def _run(rows: list[sqlite3.Row]) -> dict[str, int]:
    stats = {"judged": 0, "failed": 0, "input_tokens": 0}
    sem = asyncio.Semaphore(CONCURRENCY)
    async with AsyncTypeSafeClient() as client:
        await asyncio.gather(*(_judge_one(client, sem, r, stats) for r in rows))
    return stats


def classify(limit: int | None = None, defer: tuple[str, ...] = ()) -> dict[str, int]:
    load_env()
    store.init()
    rows = store.unjudged(taxonomy.VERSION, limit, defer)
    if not rows:
        print("nothing to judge")
        return {"judged": 0, "failed": 0, "input_tokens": 0}
    print(f"judging {len(rows)} item(s) with {taxonomy.MODEL} / taxonomy {taxonomy.VERSION}")
    events.emit("phase_start", phase="topic", total=len(rows),
                model=taxonomy.MODEL, taxonomy=taxonomy.VERSION,
                questions=list(taxonomy.questions()))
    stats = asyncio.run(_run(rows))
    events.emit("phase_end", phase="topic", judged=stats["judged"],
                failed=stats["failed"], input_tokens=stats["input_tokens"])
    cost = stats["input_tokens"] / 1_000_000 * 0.042
    print(f"judged={stats['judged']} failed={stats['failed']} "
          f"input_tokens={stats['input_tokens']} (~${cost:.4f})")
    return stats


def reprioritize() -> int:
    """Recompute `priority` from answers already stored. No model call.

    The composite in `taxonomy.priority()` is an argument about what matters,
    not a measurement, so it is expected to change. Its inputs do not: a
    verdict's relevance and noise are what
    Jev said,
    and they stay valid while the weighting is rearranged. Re-judging to apply a
    new formula would pay for the same answers twice.
    """
    rows = []
    with store.connect() as conn:
        for r in conn.execute(
                "SELECT item_id, relevance, noise "
                "FROM verdicts WHERE taxonomy = ?", (taxonomy.VERSION,)):
            rows.append((taxonomy.priority(r["relevance"] or 0.0, r["noise"] or 0.0),
                         r["item_id"]))
        conn.executemany("UPDATE verdicts SET priority = ? WHERE item_id = ?", rows)
    print(f"reprioritize: {len(rows)} verdict(s) recomputed under {taxonomy.VERSION}")
    return len(rows)
