"""Signed-in sites, read the way a person reads them.

There is no extractor in this file. There used to be one per site - a selector
for the card, one for the title, a rule for where the date hides - and every one
of them was this repo asserting something about markup it does not own. They
went stale the way assertions do: YouTube dropped the element ids and reported
zero while the page stayed perfectly readable. Worse, each failure pushed the radar towards an official API, which
means an app registration, a scope, and something other than what the account
actually sees.

So those decisions moved to where every other decision in this pipeline already
lives. `ui_read` has the page enumerate its own repeated structures and asks Jev
which one is an entry, and which part of it is the title, the link, the time.
What stays here is what is genuinely ours to say: which pages to open, how far
to scroll, what being signed out looks like, and that a verification screen is
never to be answered.

All sites share one persistent Chromium profile under state/browser-profile, so
a login done once with `radar login <site>` is reused by every later run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .. import store, ui_read
from ..paths import PROFILE
from ..store import Item
from .base import AuthRequired, Source, UA

NAV_TIMEOUT = 45_000
SETTLE_MS = 6_000

# Page titles a site shows when it has decided you are a robot. Recognising one
# is where this stops: solving it is the site's line, and it stays uncrossed.
CHALLENGE_MARKERS = {"安全验证 - 知乎", "Sina Visitor System", "安全验证",
                     "しばらくお待ちください...", "Just a moment..."}

# The dashboard reads the last three days, so an entry older than that is work
# nobody will see: it costs a judgement and then sits below the window.
MAX_AGE_DAYS = 3
# Entries whose card states no time are asked their own page, once each, and the
# answer is kept in link_dates. The cap is per run, so a first pass over a long
# feed stops somewhere sensible and the next pass carries on.
MAX_DATE_PROBES = 250
# On a feed the platform itself orders by time, the probing can stop early: once
# this many entries in a row come back outside the window, everything below them
# is older still. Only set where the order really is chronological - on a
# recommendation feed a fresh item can sit far down, and stopping would lose it.
STALE_RUN = 25

# How deep a listing is read: until it reaches what is already stored, with the
# per-site number only a ceiling. linux.do's listing turns over faster than one
# page an hour and loads nothing more on scroll, so it is paged instead.
#
# Caught up means: of the rows one step added, at least this share are already
# in `items`. Checked per step rather than per row because a chronological
# listing still carries old threads bumped by a reply.
CAUGHT_UP = 0.8
# A step adding fewer rows than this says too little to call either way.
CAUGHT_UP_MIN_ROWS = 5
# Scrolls that load nothing, in a row, before the listing is taken as exhausted.
# One is not enough: a lazy feed can miss a step while it fetches.
EMPTY_STEPS = 2


@dataclass(frozen=True)
class SiteSpec:
    """Where to look, and how to tell that the looking failed.

    `purpose` is handed to Jev as the reason the page is open. It is a sentence
    about intent, not a description of the markup - which is the part this file
    is no longer allowed to know.
    """
    name: str
    url: str
    purpose: str
    also: tuple[str, ...] = ()
    login_markers: tuple[str, ...] = ()
    needs_login: bool = True
    lang: str | None = None
    scroll: int = 6
    pause_ms: int = 2_500
    time_ordered: bool = False
    # A listing that pages by URL rather than by scrolling, as `{n}` from 1.
    # `scroll` and `max_pages` are ceilings; the reading stops earlier once it
    # has caught up with what is stored (CAUGHT_UP).
    next_page: str | None = None
    max_pages: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


SITES: dict[str, SiteSpec] = {
    "linuxdo": SiteSpec(
        name="linuxdo", url="https://linux.do/latest",
        purpose="最新スレッドの一覧から投稿を集める",
        needs_login=False, lang="zh", time_ordered=True,
        # Scrolling loads nothing here (see CAUGHT_UP); `?page=1` is the next 30.
        scroll=0, next_page="https://linux.do/latest?page={n}", max_pages=10),
    "theinformation": SiteSpec(
        name="theinformation", url="https://www.theinformation.com/",
        purpose="購読しているニュースの記事を集める",
        login_markers=("/sign-in", "/subscribe?", "Start your subscription"),
        # The front page is one of two entrances now; the publisher's feed
        # carries what it lacks. 3 was never measured; this is a ceiling.
        lang="en", scroll=10),
}

# Places the profile signs into that are not sources. ChatGPT is where the daily
# digests are delivered, so the same profile holds that session too.
EXTRA_LOGINS = {"chatgpt": "https://chatgpt.com/",
                "gemini": "https://gemini.google.com/app"}


class ProfileBusy(RuntimeError):
    """Another process is already driving a browser on the profile."""


def _context(pw: Any, headless: bool = True) -> Any:
    """Open the shared profile, or refuse if someone else already has it.

    Chromium does not fail when a second instance is pointed at a `user_data_dir`
    that is in use. It hands back a context whose pages are a three-node blank
    document with an empty title, while every request answers 200 - so the caller
    sees a site that loads and renders nothing, and the obvious reading is that the
    site is refusing an automated browser. That reading was reached on 2026-09-27,
    and it was wrong: a delivery run held the profile. `lock.py`
    records the same confusion from the other direction on 2026-09-22.
    """
    from ..lock import held_elsewhere
    if held_elsewhere():
        raise ProfileBusy(
            "別のプロセスが state/browser-profile/ を使っている。"
            "収集か配信が走っているので、終わるのを待つ。"
            "ここで開くと、どのページも 200 を返しながら空になる"
        )
    PROFILE.mkdir(parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE), headless=headless, user_agent=UA,
        viewport={"width": 1440, "height": 1000}, locale="ja-JP",
        args=["--disable-blink-features=AutomationControlled"])


def _challenged(page: Any) -> bool:
    return bool(CHALLENGE_MARKERS.intersection({page.title().strip()}))


def _drop_stale_clearance(ctx: Any, page: Any, url: str) -> bool:
    """Throw away our own expired Cloudflare pass, once, and try the page again.

    This is not a way past the check. It is the opposite: the check was being
    failed *because* the profile still held a `cf_clearance` from an earlier
    visit, and a clearance that no longer matches is worse than none - linux.do
    answered 403 to every visit, headless and headed alike, while a browser with
    no cookie at all loaded the same page normally. Deleting an expired token of
    our own is housekeeping. If the site then asks a question, it still goes
    unanswered.
    """
    if not any(c["name"] == "cf_clearance" for c in ctx.cookies(url)):
        return False
    ctx.clear_cookies(name="cf_clearance")
    page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    page.wait_for_timeout(SETTLE_MS)
    return not _challenged(page)


def _guard(spec: SiteSpec, page: Any) -> None:
    current = page.url
    html = page.content()[:6000]
    if spec.needs_login and any(m in current or m in html for m in spec.login_markers):
        raise AuthRequired(
            f"{spec.name}: not signed in (landed on {current}). "
            f"Run:  radar login {spec.name}")
    if _challenged(page):
        raise AuthRequired(
            f"{spec.name}: the site is showing its verification screen at "
            f"{current}. Nothing here solves it. Open the site once by hand "
            f"(radar login {spec.name}), clear the check, then leave it alone "
            f"for a while.")


def _caught_up(site: str, added: list[dict]) -> bool:
    """Has this step reached what earlier passes already stored? See CAUGHT_UP.

    Keyed the way `_to_items` keys a row, so a row counts as known exactly when
    storing it again would be a no-op.
    """
    urls = [(r.get("url") or "").split("#")[0].strip() for r in added]
    urls = [u for u in urls if u]
    if len(urls) < CAUGHT_UP_MIN_ROWS:
        return False
    marks = ",".join("?" * len(urls))
    with store.connect() as conn:
        known = conn.execute(
            f"SELECT COUNT(DISTINCT url) FROM items WHERE source = ? AND url IN ({marks})",
            (site, *urls)).fetchone()[0]
    return known >= CAUGHT_UP * len(set(urls))


def _known_dates(urls: list[str]) -> dict[str, str | None]:
    if not urls:
        return {}
    out: dict[str, str | None] = {}
    with store.connect() as conn:
        for i in range(0, len(urls), 400):
            chunk = urls[i:i + 400]
            marks = ",".join("?" * len(chunk))
            for r in conn.execute(
                    f"SELECT url, posted_at FROM link_dates WHERE url IN ({marks})",
                    chunk):
                out[r["url"]] = r["posted_at"]
    return out


def _remember_date(url: str, posted_at: str | None) -> None:
    with store.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO link_dates (url, posted_at, checked_at) "
            "VALUES (?,?,?)", (url, posted_at, store.now_iso()))


def _fill_dates(page: Any, spec: SiteSpec, rows: list[dict]) -> None:
    """For entries whose card states no time, ask the entry's own page.

    Asked once per URL, ever: the answer goes into link_dates, which is what
    keeps a feed of a hundred cards from re-fetching a hundred pages every run.
    """
    # A time that cannot be read is not a time. linux.do's activity cell carries
    # a title like "最初の投稿: ... 最終の投稿: ..." - two dates welded together,
    # which parse_when refuses and rightly so. Rows like that used to be dropped
    # without ever being asked, so the whole source reported zero.
    missing = [r for r in rows
               if r.get("url") and ui_read.parse_when(r.get("when")) is None]
    if not missing:
        return
    cached = _known_dates([r["url"] for r in missing])
    still = []
    for r in missing:
        if r["url"] in cached:
            r["when"] = cached[r["url"]]
        else:
            still.append(r)
    if not still:
        return
    plan = ui_read.date_plan(page, spec.name, still[0]["url"],
                             still[0].get("title", ""))
    if not plan:
        print(f"  {spec.name}: 日付欄が決まらず {len(still)} 件は日付なし")
        return
    probed = 0
    stale = 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    for r in still:
        if probed >= MAX_DATE_PROBES:
            break
        probed += 1
        try:
            when = ui_read.date_for(page, spec.name, r["url"], plan)
        except Exception:
            when = None
        r["when"] = when
        _remember_date(r["url"], when)
        if not spec.time_ordered:
            continue
        parsed = ui_read.parse_when(when)
        stale = stale + 1 if parsed and parsed < cutoff else 0
        if stale >= STALE_RUN:
            break
    if probed:
        print(f"  {spec.name}: {probed} 件の日付を各ページに問い合わせた")


def _harvest(spec: SiteSpec) -> list[dict]:
    from playwright.sync_api import sync_playwright

    rows: list[dict] = []
    seen: set[str] = set()
    with sync_playwright() as pw:
        ctx = _context(pw)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(NAV_TIMEOUT)

            def take() -> list[dict]:
                added = []
                for r in ui_read.read(page, spec.name, spec.purpose):
                    key = r.get("url") or r.get("title")
                    if key and key not in seen:
                        seen.add(key)
                        rows.append(r)
                        added.append(r)
                return added

            def open_(url: str) -> None:
                page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
                page.wait_for_timeout(SETTLE_MS)
                if _challenged(page) and _drop_stale_clearance(ctx, page, url):
                    print(f"  {spec.name}: 期限切れの cf_clearance を捨てて開き直した")
                _guard(spec, page)

            steps = pages = 0
            why = "上限"
            for i, url in enumerate((spec.url, *spec.also)):
                if i:
                    page.wait_for_timeout(spec.pause_ms)
                open_(url)
                pages += 1
                # Harvested as it scrolls, not once at the end: YouTube drops
                # what scrolled past out of the DOM, so a single read at
                # the bottom returns one screenful however far down it went.
                caught = _caught_up(spec.name, take())
                empty = 0
                for _ in range(spec.scroll if not caught else 0):
                    page.mouse.wheel(0, 2400)
                    page.wait_for_timeout(1200)
                    steps += 1
                    added = take()
                    empty = 0 if added else empty + 1
                    if empty >= EMPTY_STEPS:
                        why = "これ以上読み込まれない"
                        break
                    if _caught_up(spec.name, added):
                        caught = True
                        break
                n = 1
                while spec.next_page and not caught and n < spec.max_pages:
                    page.wait_for_timeout(spec.pause_ms)
                    open_(spec.next_page.format(n=n))
                    n += 1
                    pages += 1
                    caught = _caught_up(spec.name, take())
                if caught:
                    why = "既読に追いついた"
            print(f"  {spec.name}: {pages} ページ / スクロール {steps} 回 / "
                  f"{len(rows)} 行で止めた（{why}）")

            if spec.needs_login and not rows:
                # A signed-in page always has something on it, so zero rows is a
                # dead session or a page this no longer recognises - either way
                # something to say out loud rather than report as a quiet day.
                raise AuthRequired(
                    f"{spec.name}: signed-in page returned 0 items (at {page.url}). "
                    f"Session has expired, or the page changed shape. Try:  "
                    f"radar login {spec.name}")
            _fill_dates(page, spec, rows)
        finally:
            ctx.close()
    return rows


def _to_items(site: str, rows: list[dict], spec: SiteSpec) -> list[Item]:
    lang = spec.lang
    out: list[Item] = []
    undated = stale = approximate = 0
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_AGE_DAYS)
    for r in rows:
        url = (r.get("url") or "").split("#")[0].strip()
        title = (r.get("title") or "").strip()
        body = (r.get("body") or "").strip()
        if not url:
            continue
        if not title:
            # An entry with no headline is not an entry with no content: the
            # card's own text stands in, cut where a title would have ended.
            title = body[:140]
        if not title:
            continue
        when = ui_read.parse_when(r.get("when"))
        approx = False
        if not when and spec.time_ordered:
            # A listing that is itself ordered by time carries the recency the
            # date would have proved. linux.do /latest is that listing, and
            # insisting on a parsed date threw away all 30 of one pass's rows -
            # 520 of 520 over the corpus - for a page where everything on it is
            # recent by construction. So the fetch time stands in, and the row
            # says so: `date_from` is read by anything that needs a real
            # publication time. What stops a thread arriving twice is
            # `deliveries`, not the date.
            # That premise was half wrong: /latest is ordered by last
            # activity, so an old thread with a new reply is on it too. The
            # thread's creation time replaces this stand-in when its body is
            # read (`bodies._redate`), before it is judged or sent.
            when = now
            approx = True
        if not when:
            # Elsewhere the fetch time is not a publication time. YouTube ranks
            # its feed rather than ordering it, so an undated row there can be
            # anything.
            undated += 1
            continue
        if when < cutoff:
            stale += 1
            continue
        approximate += approx
        out.append(Item(
            source=site, source_id=url, url=url, title=title[:300],
            author=(r.get("author") or "").strip() or None,
            body=body[:4000] or None, lang=lang,
            posted_at=when.isoformat(timespec="seconds"),
            metrics={"date_from": "fetch"} if approx else {}))
    if approximate:
        print(f"  {site}: {approximate} 件は日付が読めないので取得時刻を使う"
              f"（一覧が時刻順なので新しいことは一覧が保証している）")
    if undated:
        print(f"  {site}: {undated} dropped with no date")
    if stale:
        print(f"  {site}: {stale} dropped older than {MAX_AGE_DAYS}d")
    return out


def make_fetch(site: str) -> Callable[[], list[Item]]:
    def fetch() -> list[Item]:
        spec = SITES[site]
        return _to_items(site, _harvest(spec), spec)
    return fetch


def login(site: str) -> None:
    """Open the site headed so the user can sign in; the profile keeps the session."""
    from playwright.sync_api import sync_playwright

    url = EXTRA_LOGINS.get(site) or SITES[site].url
    print(f"Opening {url} - sign in, then close the browser window.")
    with sync_playwright() as pw:
        ctx = _context(pw, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        ctx.close()
    print(f"{site}: session saved to {PROFILE}")


BROWSER_SOURCES = [
    Source("linuxdo", make_fetch("linuxdo"), cadence="fast", note="browser: 最新一覧"),
    # `youtube` (subscriptions and home feed) withdrawn on 2026-11-30 at the
    # owner's word ("YouTubeは外してください").
    Source("theinformation", make_fetch("theinformation"), requires_auth=True,
           note="browser: subscription front page"),
]
