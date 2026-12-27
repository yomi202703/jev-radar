"""Every Jev request, recorded where it is billed, kept for good.

Two kinds of line go to `state/jev-ledger.jsonl`, which is never trimmed:

- "billed": written here, by a wrapper around the SDK's `system_one` (sync and
  async). It cannot be skipped by a caller, so it is the count of what was paid
  for. It knows only the time, the tokens and which function asked.
- "verdict" / "error": the copy of each per-call event (src/radar/events.py), which
  says what the call was about - phase, source and, where there is one, the
  item id. `radar cost --waste` follows that id to whether the item ever reached
  a digest.

Why both (2026-10-03, owner: find the waste, rather than cap the spend). The
events file is trimmed to its last 12,000 lines, so no item-level record lived
longer than about a day and a half, and a call that emitted no event was never
counted at all: two judges of that time called Jev and emitted nothing per
call (both since removed). The run-log cross-check could not settle it either - it
only sees steps that print a total. A billed line per request, written below
every caller, is the count the attributed lines are checked against.

Nothing here calls Jev, and a failure to write never stops a request.
"""
from __future__ import annotations

import functools
import json
import sys
import threading
from datetime import datetime, timezone
from typing import Any

from .paths import STATE

LEDGER = STATE / "jev-ledger.jsonl"
_lock = threading.Lock()
_installed = False


def write(kind: str, **fields: Any) -> None:
    line = json.dumps({"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                       "kind": kind, **fields}, ensure_ascii=False)
    try:
        with _lock:
            with LEDGER.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:
        pass


def _caller() -> str:
    """module:function of the first frame outside this file and the SDK."""
    f = sys._getframe(2)
    while f is not None:
        mod = f.f_globals.get("__name__", "")
        if mod != __name__ and not mod.startswith("typesafe_sdk"):
            return f"{mod.removeprefix('radar.')}:{f.f_code.co_name}"
        f = f.f_back
    return "?"


def _tokens(resp: Any) -> int:
    try:
        return int(resp.usage.input_tokens)
    except Exception:
        return 0


def install() -> None:
    """Wrap system_one on both SDK clients. Idempotent."""
    global _installed
    if _installed:
        return
    try:
        from typesafe_sdk import AsyncTypeSafeClient, TypeSafeClient
    except ImportError:
        return

    sync_one = TypeSafeClient.system_one
    async_one = AsyncTypeSafeClient.system_one

    @functools.wraps(sync_one)
    def system_one(self, *args, **kwargs):
        by = _caller()
        try:
            resp = sync_one(self, *args, **kwargs)
        except Exception as exc:
            write("billed", by=by, tok=0, err=type(exc).__name__)
            raise
        write("billed", by=by, tok=_tokens(resp))
        return resp

    @functools.wraps(async_one)
    async def asystem_one(self, *args, **kwargs):
        by = _caller()
        try:
            resp = await async_one(self, *args, **kwargs)
        except Exception as exc:
            write("billed", by=by, tok=0, err=type(exc).__name__)
            raise
        write("billed", by=by, tok=_tokens(resp))
        return resp

    TypeSafeClient.system_one = system_one          # type: ignore[method-assign]
    AsyncTypeSafeClient.system_one = asystem_one    # type: ignore[method-assign]
    _installed = True
