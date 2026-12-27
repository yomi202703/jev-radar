"""Where the Jev money goes, read from what was actually billed.

Two independent records are read, so that no figure rests on one route:

- `state/jev-events.jsonl`: one line per Jev request, written by the code path
  that stores the verdict (src/radar/events.py). Per call: phase, source, tokens.
- `state/fast.log` / `state/slow.log`: the run logs, where each step prints its
  own `input_tokens=N` total. Summed per JST day, they are the check on the
  events: a caller that bills without emitting shows up as a gap between them.

The events file is trimmed to its last 12,000 lines once it passes 20,000
(events.MAX_LINES). A busy day is more than that - 9/29 made 13,172 calls - so
a day can lose its morning before it ends, and folding whole days would never
see one whole. `--archive` therefore folds every JST hour still wholly in the
file into `state/jev-cost-hourly.json`, and the report reads an hour from there
once the events no longer hold all of it. scripts/run-radar.ps1 calls it after every
run, so each hour is saved many times before it can be trimmed. Nothing here
calls Jev.
"""
from __future__ import annotations

import json
import re
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .events import LOG, PRICE_PER_MTOK
from .paths import STATE

JST = timezone(timedelta(hours=9))
ARCHIVE = STATE / "jev-cost-hourly.json"
RUN_LOGS = (STATE / "fast.log", STATE / "slow.log")
# Events further apart than this belong to different runs. The hourly run's Jev
# work is minutes long and runs start on the hour or half hour.
RUN_GAP = timedelta(minutes=15)


def usd(tokens: float) -> float:
    return tokens / 1_000_000 * PRICE_PER_MTOK


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(JST)


def _source(e: dict) -> str:
    s = e.get("source") or "-"
    # link pairs are logged as "a / b"; the order carries no meaning
    return " / ".join(sorted(s.split(" / "))) if " / " in s else s


def _tok(e: dict) -> int:
    return int(e.get("input_tokens") or 0)


def load_events() -> list[dict]:
    out = []
    if not LOG.exists():
        return out
    with LOG.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
                e["_t"] = _t(e["t"])
            except (ValueError, KeyError):
                continue
            out.append(e)
    return out


def _calls(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("kind") in ("verdict", "error")]


def _day(e: dict) -> str:
    return e["_t"].strftime("%Y-%m-%d")


def _hour(e: dict) -> str:
    return e["_t"].strftime("%Y-%m-%d %H")


def _hour_start(h: str) -> datetime:
    return datetime.strptime(h, "%Y-%m-%d %H").replace(tzinfo=JST)


# ------------------------------------------------------------------ archive
def _aggregate(calls: list[dict]) -> dict:
    agg: dict = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    for e in calls:
        cell = agg[e.get("phase") or "-"][_source(e)]
        cell[0] += 1
        cell[1] += _tok(e)
        cell[2] += e.get("kind") == "error"
    return {p: dict(s) for p, s in agg.items()}


def _archived() -> dict:
    try:
        return json.loads(ARCHIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def archive(events: list[dict]) -> int:
    """Fold every JST hour the events file still holds whole into ARCHIVE.

    Stored per hour as {phase: {source: [calls, tokens, errors]}}. The current
    hour is saved as far as it has got and overwritten by the next run.
    """
    if not events:
        return 0
    first = min(e["_t"] for e in events)
    by_hour: dict[str, list] = defaultdict(list)
    for e in _calls(events):
        by_hour[_hour(e)].append(e)
    saved = _archived()
    written = 0
    for hour, calls in by_hour.items():
        # An hour whose start is already trimmed would read as a cheap one.
        if _hour_start(hour) < first:
            continue
        saved[hour] = _aggregate(calls)
        written += 1
    ARCHIVE.write_text(json.dumps(saved, ensure_ascii=False, sort_keys=True, indent=1),
                       encoding="utf-8")
    return written


# ------------------------------------------------------------ second route
_HEADER = re.compile(rb"==== (\d{4}-\d\d-\d\d) \d\d:\d\d:\d\d  cadence=")
_TOKENS = [re.compile(rb"input_tokens=(\d+)"),
           re.compile(rb"i\x00n\x00p\x00u\x00t\x00_\x00t\x00o\x00k\x00e\x00n\x00s\x00=\x00"
                      rb"((?:\d\x00)+)")]


def run_log_tokens() -> dict[str, int]:
    """Per JST day, the sum of every step's own `input_tokens=` line.

    The run header is written by `Out-File -Encoding utf8` and the step output
    by `Tee-Object`, which writes UTF-16LE, so one file holds both. Both are
    matched on the raw bytes and put back in file order.
    """
    per_day: dict[str, int] = defaultdict(int)
    for path in RUN_LOGS:
        if not path.exists():
            continue
        raw = path.read_bytes()
        marks = [(m.start(), "day", m.group(1).decode()) for m in _HEADER.finditer(raw)]
        for pat in _TOKENS:
            marks += [(m.start(), "tok", int(m.group(1).replace(b"\x00", b"")))
                      for m in pat.finditer(raw)]
        day = None
        for _, kind, val in sorted(marks):
            if kind == "day":
                day = val
            elif day:
                per_day[day] += val
    return dict(per_day)


# ------------------------------------------------------------------- report
def _table(rows: list[list], head: list[str]) -> None:
    w = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    for r in [head, *rows]:
        print("  " + "  ".join(str(x).rjust(n) if i else str(x).ljust(n)
                               for i, (x, n) in enumerate(zip(r, w))))


def _phase_stats(calls: list[dict]) -> None:
    by: dict[str, list[int]] = defaultdict(list)
    err: dict[str, int] = defaultdict(int)
    for e in calls:
        by[e.get("phase") or "-"].append(_tok(e))
        err[e.get("phase") or "-"] += e.get("kind") == "error"
    total = sum(sum(v) for v in by.values()) or 1
    rows = []
    for p, v in sorted(by.items(), key=lambda kv: -sum(kv[1])):
        v = sorted(v)
        rows.append([p, len(v), err[p], f"{sum(v):,}", f"{sum(v) / total:.0%}",
                     f"${usd(sum(v)):.4f}", int(statistics.median(v)),
                     int(statistics.mean(v)), v[max(0, int(len(v) * 0.9) - 1)]])
    _table(rows, ["phase", "calls", "err", "tokens", "share", "usd", "median", "mean", "p90"])


def _by_day(calls: list[dict], first: datetime, hours_archived: dict) -> None:
    grid: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    src: dict[str, set] = defaultdict(set)
    for e in calls:
        if _hour_start(_hour(e)) >= first or _hour(e) not in hours_archived:
            grid[_day(e)][e.get("phase") or "-"] += _tok(e)
            src[_day(e)].add("events")
    for hour, agg in hours_archived.items():
        if _hour_start(hour) < first:
            for p, cells in agg.items():
                grid[hour[:10]][p] += sum(c[1] for c in cells.values())
            src[hour[:10]].add("archive")
    phases = sorted({p for g in grid.values() for p in g},
                    key=lambda p: -sum(g.get(p, 0) for g in grid.values()))
    rows = []
    for d in sorted(grid):
        tot = sum(grid[d].values())
        rows.append([d, "+".join(sorted(src[d])), f"${usd(tot):.3f}", f"{tot:,}",
                     *[f"{grid[d].get(p, 0) / 1000:.0f}k" for p in phases]])
    _table(rows, ["day(JST)", "from", "usd", "tokens", *phases])
    print("  Per-phase and per-source tables below read the events file only.")


def _by_source(calls: list[dict], top: int) -> None:
    by: dict[tuple, list[int]] = defaultdict(list)
    for e in calls:
        by[(e.get("phase") or "-", _source(e))].append(_tok(e))
    rows = [[p, s, len(v), f"{sum(v):,}", f"${usd(sum(v)):.4f}", int(statistics.median(v))]
            for (p, s), v in sorted(by.items(), key=lambda kv: -sum(kv[1]))[:top]]
    _table(rows, ["phase", "source", "calls", "tokens", "usd", "median"])


def _runs(calls: list[dict]) -> list[list[dict]]:
    runs: list[list[dict]] = []
    for e in sorted(calls, key=lambda e: e["_t"]):
        if runs and e["_t"] - runs[-1][-1]["_t"] <= RUN_GAP:
            runs[-1].append(e)
        else:
            runs.append([e])
    return runs


def _by_run(calls: list[dict]) -> None:
    rows = []
    for r in _runs(calls):
        tok = sum(_tok(e) for e in r)
        ph: dict[str, int] = defaultdict(int)
        for e in r:
            ph[e.get("phase") or "-"] += _tok(e)
        main = ", ".join(f"{p} {v / tok:.0%}" for p, v in
                         sorted(ph.items(), key=lambda kv: -kv[1])[:3]) if tok else ""
        rows.append([r[0]["_t"].strftime("%m-%d %H:%M"), len(r), f"{tok:,}",
                     f"${usd(tok):.4f}", main])
    _table(rows, ["run start", "calls", "tokens", "usd", "largest phases"])


def _heaviest(calls: list[dict], top: int) -> None:
    rows = [[e.get("phase"), _source(e)[:24], f"{_tok(e):,}", (e.get("title") or "")[:60]]
            for e in sorted(calls, key=lambda e: -_tok(e))[:top]]
    _table(rows, ["phase", "source", "tokens", "title"])


def _cross_check(first: datetime, calls: list[dict]) -> None:
    ev: dict[str, int] = defaultdict(int)
    for e in calls:
        ev[_day(e)] += _tok(e)
    logs = run_log_tokens()
    start = first.strftime("%Y-%m-%d")
    rows = []
    for d in sorted(set(ev) | {k for k in logs if k >= start}):
        a, b = ev.get(d, 0), logs.get(d, 0)
        rows.append([d, f"{a:,}", f"{b:,}", f"{(a - b) / b:+.1%}" if b else "-",
                     "events start mid-day" if d == start else ""])
    _table(rows, ["day(JST)", "events", "run logs", "diff", ""])
    print("  A gap means a caller billed without an event, or a step printed no total."
          " Run-log days follow each run's start; events follow their own time.")


def report(since: str | None, until: str | None, split: str | None, top: int) -> None:
    events = load_events()
    if not events:
        print("no events")
        return
    first = min(e["_t"] for e in events)

    def inside(d: str) -> bool:
        return (not since or d >= since) and (not until or d <= until)

    calls = [e for e in _calls(events) if inside(_day(e))]
    arch = {h: v for h, v in _archived().items() if inside(h[:10])}
    print(f"events file covers {first:%Y-%m-%d %H:%M} JST onward; {len(calls)} calls in range;"
          f" price ${PRICE_PER_MTOK}/MTok input")
    print("\n[per day]")
    _by_day(calls, first, arch)
    if not calls:
        return
    print("\n[per phase]")
    _phase_stats(calls)
    print(f"\n[phase x source, top {top}]")
    _by_source(calls, top)
    print("\n[per run]")
    _by_run(calls)
    print(f"\n[heaviest single calls, top {min(top, 10)}]")
    _heaviest(calls, min(top, 10))
    if split:
        print(f"\n[before / after {split}]  (a partial day lowers its side's per-day figure)")
        for label, part in (("before", [e for e in calls if _day(e) < split]),
                            ("after", [e for e in calls if _day(e) >= split])):
            days = {_day(e) for e in part}
            if days:
                tok = sum(_tok(e) for e in part)
                print(f"  {label}: {len(days)} day(s), ${usd(tok) / len(days):.3f}/day")
                _phase_stats(part)
    print("\n[cross-check against the run logs]")
    _cross_check(first, calls)
