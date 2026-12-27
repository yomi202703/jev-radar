"""Run every enabled source. One source failing is recorded, never fatal."""
from __future__ import annotations

from urllib.parse import urlsplit

from . import store
from .source_policy import is_github_release_url, is_linuxdo_url
from .sources.base import AuthRequired, Source
from .sources.browser import BROWSER_SOURCES
from .sources.feeds import FEED_SOURCES
from .sources.org_blogs import ORG_BLOG_SOURCES, fetch_org_blogs
from .sources.public_api import PUBLIC_SOURCES

# jiqizhixin is intentionally absent: as of 2026-09-20 the site retired its
# public article listing (/articles and /rss both redirect to the data-service
# page), so the old fetcher can only ever return zero rows.
ALL_SOURCES: list[Source] = [*PUBLIC_SOURCES, *FEED_SOURCES,
                             *ORG_BLOG_SOURCES, *BROWSER_SOURCES]
# openreview was here until 2026-09-30. It needed an account that was never
# set, so it returned 0 items on every run; removed at the owner's word.
BY_NAME = {s.name: s for s in ALL_SOURCES}
# Keep routing history from retired collectors without scheduling new fetches.
ITEM_SOURCES = (*BY_NAME, "ux_blogs", "news")


def is_nodeseek_url(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return host == "nodeseek.com" or host.endswith(".nodeseek.com")


def collect(only: list[str] | None = None, cadence: str = "all",
            browser: bool = True) -> dict[str, dict]:
    """Fetch every source. `browser=False` leaves out the ones that open the
    shared profile, for a pass that runs beside a delivery holding it."""
    store.init()
    targets = [BY_NAME[n] for n in only] if only else ALL_SOURCES
    if not only and cadence != "all":
        targets = [s for s in targets if s.cadence == cadence]
    if not browser:
        names = {s.name for s in BROWSER_SOURCES}
        skipped = [s.name for s in targets if s.name in names]
        targets = [s for s in targets if s.name not in names]
        if skipped:
            print(f"  ブラウザを使う {', '.join(skipped)} は今回飛ばす（配信がプロファイルを使っている）")
    report: dict[str, dict] = {}
    for src in targets:
        source_coverage = {}
        try:
            items = (fetch_org_blogs(source_coverage=source_coverage)
                     if src.name == "org_blogs" else src.fetch())
        except AuthRequired as exc:
            store.record_run(src.name, "auth_required", detail=str(exc))
            report[src.name] = {"status": "auth_required", "detail": str(exc)}
            print(f"{src.name:14s} AUTH REQUIRED - {exc}")
            continue
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            store.record_run(src.name, "error", detail=detail[:500])
            report[src.name] = {"status": "error", "detail": detail}
            print(f"{src.name:14s} ERROR - {detail[:160]}")
            continue

        items = [item for item in items if not (
            item.source == 'linuxdo' or is_linuxdo_url(item.url)
            or is_nodeseek_url(item.url) or is_github_release_url(item.url))]
        new = store.upsert_items(items, source_coverage=source_coverage)
        status = "ok" if items else "empty"
        store.record_run(src.name, status, fetched=len(items), new_items=new)
        report[src.name] = {"status": status, "fetched": len(items), "new": new}
        print(f"{src.name:14s} {status:5s} fetched={len(items):4d} new={new:4d}")
    return report
