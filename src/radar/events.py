"""What Jev actually did, one line per request, as it happens.

This is a record, not a demo. Every line here is written at the moment a real
`system_one` call returns (or fails), by the same code path that stores the
verdict - there is no separate producer and nothing is replayed or simulated.
If the pipeline is not running, the file simply stops growing, and the live
page says idle rather than inventing motion.

The file is JSON Lines under state/, tailed by `radar serve`. It is capped by
line count: this is a window onto what is happening now, not an audit log, and
the verdicts themselves are in the database.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from typing import Any

from . import jev_ledger
from .paths import STATE

LOG = STATE / "jev-events.jsonl"
MAX_LINES = 20_000
TRIM_TO = 12_000
PRICE_PER_MTOK = 0.042          # Jev input; output is free

_lock = threading.Lock()
_since_check = 0


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def emit(kind: str, **fields: Any) -> None:
    """Append one event. Never raises: a broken log must not stop a judgement."""
    global _since_check
    line = json.dumps({"t": now(), "kind": kind, **fields}, ensure_ascii=False)
    if kind in ("verdict", "error"):
        # This file is trimmed; the ledger is not. See src/radar/jev_ledger.py.
        jev_ledger.write(kind, phase=fields.get("phase"), source=fields.get("source"),
                         item=fields.get("item_id"), tok=int(fields.get("input_tokens") or 0))
    try:
        with _lock:
            with LOG.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            _since_check += 1
            if _since_check >= 500:
                _since_check = 0
                _trim()
    except Exception:
        pass


def _trim() -> None:
    try:
        if not LOG.exists() or os.path.getsize(LOG) < 4_000_000:
            return
        lines = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > MAX_LINES:
            LOG.write_text("\n".join(lines[-TRIM_TO:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def cost(input_tokens: int) -> float:
    return input_tokens / 1_000_000 * PRICE_PER_MTOK
