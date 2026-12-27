from __future__ import annotations

import html
import json
import re
import threading
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import discover_ai, followed, schedule, store
from .discover_ai import BadReply, ModelFailed
from .followed import host as _host, norm as _norm
from .paths import OUT
from .source_policy import NOT_POST_WORDS, is_github_release_url, is_linuxdo_url

REPORT_DIR = OUT / "discover"
UA = {"User-Agent": "jev-radar/1.0"}
DUE_AFTER = timedelta(days=6)
MAX_ADD = 10            # a week's additions; the rest wait for the next week
RETRY_AFTER = timedelta(days=56)   # a name that yielded no feed is asked again after this
CORPUS_DAYS = 28
CORPUS_MIN = 4          # items naming the organisation in that window
CORPUS_SOURCES = 2      # from at least this many sources, so one feed's habit is not a trend
HEADLINE_RELEVANCE = 0.5
EDITED_NEWS = ("theinformation", "news")
INDEX_PATHS = ("/blog", "/news", "/research", "/changelog", "/updates")
INDEX_MIN = 3
INDEX_PROBES = 15
POST_WORDS = frozenset("""announcement announcements article articles blog blogs changelog changelogs
    insight insights journal news newsroom notes paper papers post posts press publication publications
    release releases research stories story update updates""".split())
YEAR = re.compile(r"(?:19|20)\d\d")
MONTH = re.compile(r"0?[1-9]|1[0-2]|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
                   r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
FRESH_DAYS = 180        # a feed whose newest post is older than this is a dead blog

RUN_S = 17 * 60
HEADLINES_S = 6 * 60
BOARDS_S = 9 * 60
HEADLINE_BATCH = 30
HEADLINE_WORKERS = 4
PICK_RESERVE = 2500
MIN_NEURONS = 500
LOOKED_MAX = 60
CHUNK = 5
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIDATA_GAP_S = 6.5
CANDIDATES_MAX = 6
PAGE_CHARS = 1200
CHALLENGE_TITLES = ("just a moment", "attention required", "checking your browser", "access denied")
OPENROUTER_PROVIDERS = "https://openrouter.ai/api/v1/providers"

DA_INDEX = "https://intelligence.ai/leaderboard"
ARENA_INDEX = "https://arena.ai/leaderboard"
OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"
# Not developers: OpenRouter's own router and its unnamed trial models.
OPENROUTER_SKIP = {"openrouter", "stealth", "switchpoint"}
PLACEHOLDERS = OPENROUTER_SKIP | {"fake-provider"}
OPENROUTER_RECENT_DAYS = 90
AA_BOARDS = (
    "https://artificialanalysis.ai/leaderboards/models",
    "https://artificialanalysis.ai/image/leaderboard/text-to-image",
    "https://artificialanalysis.ai/image/leaderboard/editing",
    "https://artificialanalysis.ai/video/leaderboard/text-to-video",
    "https://artificialanalysis.ai/video/leaderboard/image-to-video",
    "https://artificialanalysis.ai/video/leaderboard/video-editing",
    "https://artificialanalysis.ai/text-to-speech/leaderboard/provider-voice",
    "https://artificialanalysis.ai/text-to-speech/leaderboard/controlled-voice",
    "https://artificialanalysis.ai/music/leaderboard/instrumental",
    "https://artificialanalysis.ai/music/leaderboard/vocals",
    "https://artificialanalysis.ai/speech-to-speech/arena",
)
FEED_PATHS = ("/feed", "/rss.xml", "/feed.xml", "/atom.xml", "/index.xml", "/blog.xml",
              "/blog/rss.xml", "/blog/feed", "/blog/feed.xml", "/blog/atom.xml",
              "/news/rss.xml", "/changelog.xml", "/changelog/rss.xml")
_ALT = re.compile(r"""<link[^>]+type=["']application/(?:rss|atom)\+xml["'][^>]*>""", re.I)
_HREF = re.compile(r"""href=["']([^"']+)["']""", re.I)


JST = timezone(timedelta(hours=9))


def _now() -> datetime:
    return datetime.now(JST)


def due(state: dict | None = None) -> bool:
    last = (state if state is not None else followed.load_state()).get("last_run")
    return not last or _now() - datetime.fromisoformat(last) >= DUE_AFTER


def too_close_to_full_run(now: datetime) -> bool:
    return schedule.next_due(now) - now < schedule.BACKSTOP_ENDS_BEFORE


# ------------------------------------------------------------------- bench
def _logo_key(src: str) -> str:
    stem = src.rsplit("/", 1)[-1].split("?")[0].rsplit(".", 1)[0]
    return re.sub(r"(?i)[-_]?(logo|transparent|sparkle|logotransparent)\b", "", stem).strip("-_") or stem


def bench_creators(until: float | None = None, answered: dict | None = None) -> dict[str, dict]:
    """Every developer on the two leaderboards, keyed by site and logo file."""
    from playwright.sync_api import sync_playwright

    found: dict[str, dict] = {}
    answered = {} if answered is None else answered
    boards: list[str] = []

    def late() -> bool:
        return until is not None and time.monotonic() > until

    def take(site: str, board: str, imgs: list[list[str]], marker: str, alt_is_org: bool) -> None:
        if any(marker in src for _, src in imgs):
            answered[site] = answered.get(site, 0) + 1
        for alt, src in imgs:
            if marker not in src:
                continue
            if _logo_key(src).replace("-", "") in ("designarena", "intelligencemark",
                                                   "artificialanalysis"):
                continue    # the board's own mark
            key = f"{site}:{_logo_key(src)}"
            c = found.setdefault(key, {"site": site, "logo": _logo_key(src), "name": None,
                                       "models": [], "boards": []})
            alt = re.sub(r"(?i)\s*logo$", "", alt.replace("\n", " ")).strip()
            if alt_is_org and alt:
                c["name"] = c["name"] or alt
            elif alt and alt not in c["models"] and len(c["models"]) < 5:
                c["models"].append(alt)
            if board not in c["boards"]:
                c["boards"].append(board)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(extra_http_headers=UA)
        page.set_default_timeout(60_000)

        def imgs_of(url: str) -> list[list[str]]:
            if late():
                return []
            try:
                page.goto(url, wait_until="networkidle")
                page.wait_for_timeout(1500)
                return page.eval_on_selector_all(
                    "img", "els => els.map(e => [e.alt || '', e.getAttribute('src') || ''])")
            except Exception as exc:
                print(f"  discover: {url} を読めない（{type(exc).__name__}）")
                return []

        try:
            for b in AA_BOARDS:
                take("artificialanalysis", b.split("artificialanalysis.ai/", 1)[-1],
                     imgs_of(b), "/img/logos/", True)
            if not late():
                answered["arena"] = _arena(page, found, late)
            if not late():
                try:
                    page.goto(DA_INDEX, wait_until="networkidle")
                    page.wait_for_timeout(1500)
                    under = page.url.split("?")[0].rstrip("/") + "/"
                    boards = sorted({h.split("#")[0] for h in page.eval_on_selector_all(
                        "a", "els => els.map(e => e.href)") if h.startswith(under)})
                except Exception as exc:
                    print(f"  discover: Design Arena の一覧を読めない（{type(exc).__name__}）")
                for b in boards:
                    take("designarena", b.rsplit("/", 1)[-1], imgs_of(b), "/model-logos/", False)
        finally:
            browser.close()
    answered["openrouter"] = _openrouter(found)
    print(f"  discover/bench: 読めたページ {answered}、開発元 {len(found)}")
    return found


# A board row reads "<model>" then "<Lab> · <licence>"; the lab is the only
# line of that shape whose right side is a licence word.
_ARENA_LAB = re.compile(r"(.{2,60}?) · (Proprietary|Open Source|Open|Apache.*|MIT|"
                        r"Llama.*|Gemma.*|CC.*|Other|.*[Ll]icen[cs]e.*)")


def _arena(page: Any, found: dict[str, dict], late=lambda: False) -> int:
    try:
        page.goto(ARENA_INDEX, wait_until="networkidle")
        boards = sorted({h.rstrip("/") for h in page.eval_on_selector_all(
            "a", "els => els.map(e => e.href)")
            if h.startswith(ARENA_INDEX + "/") and not h.endswith("/pareto")} - {ARENA_INDEX})
    except Exception as exc:
        print(f"  discover: arena.ai の一覧を読めない（{type(exc).__name__}）")
        return 0
    read = 0
    for b in boards:
        if late():
            break
        try:
            page.goto(b, wait_until="networkidle")
            page.wait_for_timeout(1500)
            lines = [x.strip() for x in page.inner_text("body").splitlines() if x.strip()]
        except Exception as exc:
            print(f"  discover: {b} を読めない（{type(exc).__name__}）")
            continue
        read += 1
        for i, line in enumerate(lines):
            m = _ARENA_LAB.fullmatch(line)
            if not m or i == 0:
                continue
            lab = m.group(1).strip()
            c = found.setdefault(f"arena:{_norm(lab)}", {"site": "arena", "logo": _norm(lab),
                                 "name": lab, "models": [], "boards": []})
            if lines[i - 1] not in c["models"] and len(c["models"]) < 5:
                c["models"].append(lines[i - 1])
            board = b.split("/leaderboard/", 1)[-1]
            if board not in c["boards"]:
                c["boards"].append(board)
    return read


def _openrouter(found: dict[str, dict]) -> int:
    from .sources.base import get_json
    try:
        models = get_json(OPENROUTER_MODELS, timeout=30)["data"]
    except Exception as exc:
        print(f"  discover: OpenRouter のモデル一覧を読めない（{type(exc).__name__}）")
        return 0
    # Newest first, so a developer's example models are its latest.
    for m in sorted(models, key=lambda m: -(m.get("created") or 0)):
        author, _, model = (m.get("id") or "").partition("/")
        author = author.lstrip("~")
        if not author or author in OPENROUTER_SKIP or model.endswith(":batch"):
            continue
        # A developer whose newest model is old is a 2023 fine-tuner (Gryphe,
        # Undi95, Mancer on the 2026-09-30 list), not one to start following.
        if f"openrouter:{author}" not in found and \
                time.time() - (m.get("created") or 0) > OPENROUTER_RECENT_DAYS * 86400:
            continue
        c = found.setdefault(f"openrouter:{author}", {"site": "openrouter", "logo": author,
                             "name": None, "models": [], "boards": []})
        if len(c["models"]) < 5:
            c["models"].append(m.get("name") or model)
        if not c["boards"]:
            c["boards"].append(datetime.fromtimestamp(m.get("created") or 0, JST).strftime("added %Y-%m-%d"))
    return len(models)


# -------------------------------------------------------------------- feeds
def _fetch(url: str) -> str | None:
    from .sources.base import get_text
    try:
        return get_text(url, timeout=20, headers=UA)
    except Exception:
        return None


def _fresh_feed(text: str | None) -> int:
    """Posts in a feed newer than FRESH_DAYS, or 0 when it is not a live feed."""
    import feedparser
    from .sources.org_blogs import _is_feed
    if not text or not _is_feed(text):
        return 0
    cutoff = _now() - timedelta(days=FRESH_DAYS)
    n = 0
    for e in feedparser.parse(text).entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t and datetime(*t[:6], tzinfo=timezone.utc) >= cutoff:
            n += 1
    return n


def find_feed(site: str, until: float) -> tuple | None:
    """(url, how[, roster keys]) for a live feed or dated index on the organisation's own site."""
    tried: set[str] = set()

    def ok(url: str) -> bool:
        if url in tried or time.monotonic() > until:
            return False
        tried.add(url)
        return _fresh_feed(_fetch(url)) > 0

    for tag in _ALT.findall(_fetch(site) or ""):
        m = _HREF.search(tag)
        if m and ok(urllib.parse.urljoin(site, m.group(1))):
            return urllib.parse.urljoin(site, m.group(1)), f"feed linked from {site}"
    root = f"{urllib.parse.urlparse(site).scheme}://{urllib.parse.urlparse(site).netloc}"
    for path in FEED_PATHS:
        if ok(root + path):
            return root + path, "feed at a common path"
    # No feed: an index page whose own links lead to dated posts. A home page
    # read this way yields whatever it links to - on the 2026-09-30 trial, Prime
    # Intellect's and LucidQuery's "posts" were their status pages and Upstage's
    # was its pricing - so the usual blog paths are tried before the bare site,
    # and an index needs INDEX_MIN dated links, not one.
    cutoff = _now() - timedelta(days=FRESH_DAYS)
    for p, beneath in [*((root + path, True) for path in INDEX_PATHS), (site, False)]:
        if time.monotonic() > until:
            break
        d = _post_dir(p, cutoff, beneath)
        if d:
            return p, "index with dated posts", {"post_dir": d}
    return None


def _holds_posts(directory: str, index: str, beneath: bool) -> bool:
    path = directory.lower()
    parts = [p for p in path.split("/") if p]
    words = {w for p in parts for w in re.split(r"[-_]", p)}
    if (words & NOT_POST_WORDS or any(YEAR.fullmatch(w) for w in words)
            or any(MONTH.fullmatch(p) for p in parts)):
        return False
    own = urllib.parse.urlparse(index).path.lower().rstrip("/") + "/"
    return bool(words & POST_WORDS) or (beneath and path.startswith(own))


def _post_dir(index: str, cutoff: datetime, beneath: bool) -> str | None:
    from .sources import org_blogs
    try:
        html = org_blogs.get_text(index, timeout=20)
    except Exception:
        return None
    if org_blogs._is_feed(html):
        return None
    dirs = Counter(org_blogs.post_dir_of(c[0]) for c in org_blogs._candidates(index, html))
    best, best_n = None, 0
    for d, links in dirs.most_common():
        if d == "/" or links < INDEX_MIN or not _holds_posts(d, index, beneath):
            continue
        try:
            n = len(org_blogs._one({"url": index, "name": _host(index), "org": _host(index),
                                    "post_dir": d, "auto": True, "_probe_cap": INDEX_PROBES}, cutoff))
        except Exception:
            continue
        if n > best_n:
            best, best_n = d, n
    return best if best_n >= INDEX_MIN else None


def _kept_off_site(source: str, url: str) -> bool:
    from .collect import is_nodeseek_url
    return (source == "linuxdo" or is_linuxdo_url(url or "") or is_nodeseek_url(url or "")
            or is_github_release_url(url or ""))


def _corpus(now: datetime) -> list[tuple[str, str]]:
    """(source, title + body) for every item in the counting window."""
    from . import store
    from .collect import ITEM_SOURCES
    since = (now - timedelta(days=CORPUS_DAYS)).astimezone(timezone.utc).isoformat(timespec="seconds")
    marks = ",".join("?" * len(ITEM_SOURCES))
    with store.connect() as conn:
        return [(r[0], f"{r[1] or ''}\n{r[2] or ''}") for r in conn.execute(
            f"""SELECT source, title, body, url FROM items
                 WHERE posted_at >= ? AND source IN ({marks})""",
            (since, *ITEM_SOURCES)) if not _kept_off_site(r[0], r[3])]


def mention_pattern(name: str, flags: int = 0) -> re.Pattern:
    """Keep Latin names out of longer words; CJK names can touch other text."""
    esc = re.escape(name.strip())
    return re.compile(rf"(?<![\w-]){esc}(?![\w-])" if name.isascii() else esc, flags)


def mentions(name: str, corpus: list[tuple[str, str]]) -> tuple[int, set[str]]:
    """Items naming the organisation, and the sources they came from.

    Case-sensitive and on word boundaries: "Figure" the company, not "figure";
    "Glean", not "gleaned". Latin names only get the boundary - 字节跳动 has none.
    """
    rx = mention_pattern(name)
    hit = [src for src, text in corpus if rx.search(text)]
    return len(hit), set(hit)


@dataclass
class Lead:
    name: str
    via: str
    evidence: str
    count: int = 0
    sites: list[str] = field(default_factory=list)


RANK = {"headline": 0, "bench": 1, "mentions": 2, "providers": 3}


class Leads:
    def __init__(self, known: followed.Followed, state: dict, now: datetime) -> None:
        self.known, self.now = known, now
        self.rejected = list(state.get("rejected", {}))
        self.tried = state.get("tried", {})
        self.found: dict[str, Lead] = {}
        self.off: dict[str, tuple[str, str, str]] = {}

    def add(self, name: str, via: str, evidence: str, count: int = 0,
            sites: list[str] | None = None) -> None:
        name = " ".join((name or "").split())
        key = _norm(name)
        if (len(key) < 2 or self.known.has(name)
                or any(followed.same(key, off) for off in self.rejected)):
            return
        why = self.known.switched_off(name)
        if why:
            self.off.setdefault(key, (name, why, evidence))
            return
        lead = self.found.get(key)
        if lead is None:
            self.found[key] = Lead(name, via, evidence[:300], count, list(sites or []))
            return
        lead.sites = list(dict.fromkeys([*lead.sites, *(sites or [])]))
        lead.count = max(lead.count, count)
        if RANK[via.split(":")[0]] < RANK[lead.via.split(":")[0]]:
            lead.via, lead.evidence = via, evidence[:300]

    def ranked(self) -> list[Lead]:
        def open_again(key: str) -> bool:
            last = self.tried.get(key)
            return not last or self.now - datetime.fromisoformat(last["at"]) >= RETRY_AFTER
        return sorted((v for k, v in self.found.items() if open_again(k)),
                      key=lambda v: (RANK[v.via.split(":")[0]], -v.count))


@dataclass
class Headline:
    title: str
    source: str
    edited: bool


def headlines(now: datetime) -> list[Headline]:
    from .collect import ITEM_SOURCES
    since = (now - timedelta(days=CORPUS_DAYS)).astimezone(timezone.utc).isoformat(timespec="seconds")
    marks = ",".join("?" * len(ITEM_SOURCES))
    with store.connect() as conn:
        rows = conn.execute(
            f"""SELECT i.title, i.source, i.metrics, v.relevance, i.url FROM items i
                  LEFT JOIN verdicts v ON v.item_id = i.id
                 WHERE i.posted_at >= ? AND i.title IS NOT NULL AND i.source IN ({marks})
                 ORDER BY i.posted_at DESC""", (since, *ITEM_SOURCES)).fetchall()
    out: dict[str, Headline] = {}
    for title, source, metrics, relevance, url in rows:
        if _kept_off_site(source, url):
            continue
        edited = source in EDITED_NEWS
        if source == "org_blogs":
            try:
                edited = (json.loads(metrics or "{}") or {}).get("org") in followed.PRESS
            except ValueError:
                edited = False
        if not edited and (relevance is None or relevance < HEADLINE_RELEVANCE):
            continue
        title = " ".join(title.split())[:200]
        if title and (title not in out or edited and not out[title].edited):
            out[title] = Headline(title, source, edited)
    return sorted(out.values(), key=lambda h: not h.edited)


class Reading:
    def __init__(self, heads: list[Headline], models: discover_ai.Models,
                 neurons: float, until: float) -> None:
        self.models, self.neurons, self.until = models, neurons, until
        with store.connect() as conn:
            have = {r["title"]: (json.loads(r["companies"]), json.loads(r["raised"]))
                    for r in conn.execute("SELECT title, companies, raised FROM headline_reads "
                                          "WHERE model = ? AND question = ?",
                                          (discover_ai.GEMMA, discover_ai.HEADLINE_QUESTION))}
        self.reads = {h.title: have[h.title] for h in heads if h.title in have}
        todo = [h.title for h in heads if h.title not in have]
        self.batches = [todo[i:i + HEADLINE_BATCH] for i in range(0, len(todo), HEADLINE_BATCH)]
        self.total = len(todo)
        self.bad = 0
        self.failed: Exception | None = None

    def one(self, batch: list[str]) -> None:
        try:
            got = self.models.read_headlines(batch)
        except BadReply as exc:
            self.bad += 1
            print(f"  discover/headlines: 返答の形が違うので使わない（{exc}）")
            return
        now = store.now_iso()
        with store.connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO headline_reads VALUES (?, ?, ?, ?, ?, ?)", [
                (title, discover_ai.GEMMA, json.dumps(names, ensure_ascii=False),
                 json.dumps(money, ensure_ascii=False), now, discover_ai.HEADLINE_QUESTION)
                for title, (names, money) in zip(batch, got)])
        self.reads.update(zip(batch, got))

    def rest(self) -> None:
        done = 1
        try:
            with ThreadPoolExecutor(max_workers=HEADLINE_WORKERS) as pool:
                while done < len(self.batches):
                    each = self.models.spent / done
                    wave = self.batches[done:done + HEADLINE_WORKERS]
                    if (time.monotonic() > self.until
                            or self.models.spent + each * len(wave) > self.neurons
                            or (self.bad >= HEADLINE_WORKERS and not self.reads)):
                        break
                    list(pool.map(self.one, wave))
                    done += len(wave)
        except Exception as exc:
            self.failed = exc

    @property
    def unread(self) -> int:
        return self.total - sum(title in self.reads for batch in self.batches for title in batch)


def _base_domain(name: str) -> str:
    labels = name.split(".")
    keep = 3 if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "ne", "or", "ac") else 2
    return ".".join(labels[-keep:])


def policy_sites(provider: dict) -> list[str]:
    out: list[str] = []
    for key in ("privacy_policy_url", "terms_of_service_url"):
        name = _host(provider.get(key) or "")
        if not name or followed.shared_host(name):
            continue
        out.append(f"https://{_base_domain(name)}")
        if name != _base_domain(name):
            out.append(f"https://{name}")
    return list(dict.fromkeys(out))


def providers() -> list[dict]:
    from .sources.base import get_json
    data = get_json(OPENROUTER_PROVIDERS, timeout=30, headers=UA)["data"]
    return [p for p in data if p.get("name") and p.get("slug") not in PLACEHOLDERS]


class Wikidata:
    def __init__(self) -> None:
        self.last = 0.0
        self.refused = False

    def _ask(self, key: str, **params: str) -> Any:
        from .sources.base import get_json
        if self.refused:
            return None
        time.sleep(max(0.0, self.last + WIKIDATA_GAP_S - time.monotonic()))
        self.last = time.monotonic()
        url = WIKIDATA_API + "?" + urllib.parse.urlencode({**params, "format": "json"})
        try:
            reply = get_json(url, timeout=20, headers=UA)
        except Exception as exc:
            if getattr(exc, "code", 0) in (403, 429):
                self.refused = True
            print(f"  discover/wikidata: 調べられない（{type(exc).__name__}）")
            return None
        if key not in reply:
            print(f"  discover/wikidata: 調べられない（{reply.get('error', {}).get('code', '形が違う')}）")
            return None
        return reply[key]

    def sites_of(self, names: list[str]) -> dict[str, list[str] | None]:
        ids: dict[str, list[str] | None] = {}
        for name in names:
            hits = self._ask("search", action="wbsearchentities", search=name,
                             language="en", type="item", limit="5")
            ids[name] = None if hits is None else [h["id"] for h in hits]
        wanted = [i for found in ids.values() for i in found or ()][:50]
        entities = self._ask("entities", action="wbgetentities", ids="|".join(wanted),
                             props="claims") if wanted else {}
        out: dict[str, list[str] | None] = {}
        for name, found in ids.items():
            if found is None or (found and entities is None):
                out[name] = None
                continue
            values = [claim.get("mainsnak", {}).get("datavalue", {}).get("value")
                      for i in found
                      for claim in entities.get(i, {}).get("claims", {}).get("P856", [])]
            out[name] = [v for v in values if isinstance(v, str)]
        return out


def usable(urls: list[str]) -> list[str]:
    out: dict[str, str] = {}
    for url in urls:
        parts = urllib.parse.urlsplit(url or "")
        name = _host(url or "")
        if parts.scheme in ("http", "https") and name and not followed.shared_host(name):
            out.setdefault(name, url)
    return list(out.values())[:CANDIDATES_MAX]


def page_text(url: str) -> str | None:
    from .sources import org_blogs
    from .sources.base import get_text
    try:
        page = get_text(url, timeout=15, headers=UA)[:2_000_000]
    except Exception:
        return None
    title = org_blogs.TITLE_TAG.search(page)
    title = " ".join(html.unescape(title.group(1)).split()) if title else ""
    if title.casefold().startswith(CHALLENGE_TITLES):
        return None
    text = html.unescape(org_blogs._visible(org_blogs.MENUS.sub(" ", page))).strip()
    said = [f"title: {title}", f"description: {org_blogs._summary(page) or ''}",
            f"text: {text[:PAGE_CHARS]}"]
    return "\n".join(said) if title or text else None


def pages(urls: list[str]) -> dict[str, str]:
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return {url: text for url, text in zip(urls, pool.map(page_text, urls)) if text}


def _entry(lead: Lead, url: str, how: str, extra: dict, certainty: float, now: datetime) -> dict:
    return {"source_id": f"s_auto_{_norm(lead.name)[:40]}", "kind": "org_blog", "name": lead.name,
            "url": url, "org": lead.name, "group_name": None, "enabled": 1, **extra,
            "auto": {"added": now.strftime("%Y-%m-%d"), "via": lead.via,
                     "found": how, "evidence": lead.evidence[:200], "certainty": certainty}}


def look(leads: list[Lead], known: followed.Followed, models: discover_ai.Models,
         settings: dict, until: float, max_add: int, now: datetime,
         say: Any = print) -> tuple[list[dict], dict, list[str]]:
    wikidata = Wikidata()
    added: list[dict] = []
    missed: dict[str, tuple[Lead, str, bool]] = {}
    hosts = set(known.hosts)
    certainty_needed = settings["certainty"]

    def closed(url: str) -> str | None:
        if _host(url) in known.removed_hosts:
            return f"外した発信元と同じサイト（{_host(url)}）"
        return f"追っている発信元と同じサイト（{_host(url)}）" if _host(url) in hosts else None

    unasked: list[Lead] = []
    replies = bad = done = 0
    for start in range(0, min(len(leads), LOOKED_MAX), CHUNK):
        if len(added) >= max_add or time.monotonic() > until - 90 or not models.fits_another_call():
            break
        chunk = leads[start:start + CHUNK]
        given = wikidata.sites_of([c.name for c in chunk if not usable(c.sites)])
        urls = {c.name: usable([*c.sites, *(given.get(c.name) or [])]) for c in chunk}
        unguessed: set[str] = set()
        for lead in chunk:
            if not usable(lead.sites):
                if not models.fits_another_call():
                    unasked.append(lead)
                    continue
                try:
                    guess = models.guess_site(lead.name, lead.evidence)
                except BadReply:
                    unguessed.add(lead.name)
                    continue
                urls[lead.name] = usable([guess or "", *urls[lead.name]])
        texts = pages([u for found in urls.values() for u in found])
        picked: list[tuple[Lead, str, float]] = []
        for lead in chunk:
            if lead in unasked:
                continue
            key = _norm(lead.name)
            shown = [(u, texts[u]) for u in urls[lead.name] if u in texts]
            if not shown:
                missed[key] = (lead, f"候補のサイトを読めない（{'、'.join(urls[lead.name])}）"
                               if urls[lead.name] else "公式サイトが分からない",
                               given.get(lead.name, []) is not None and lead.name not in unguessed)
                continue
            if not models.fits_another_call():
                unasked.append(lead)
                continue
            try:
                pick, certainty = models.pick_site(settings["site_model"], lead.name,
                                                   lead.evidence, shown)
            except BadReply as exc:
                bad += 1
                say(f"  discover/site: {lead.name} の返答の形が違うので使わない（{exc}）")
                missed[key] = (lead, "モデルの返答の形が違う", False)
                continue
            replies += 1
            if pick is None:
                missed[key] = (lead, "どの候補も公式サイトと判断できない", True)
            elif closed(shown[pick][0]):
                missed[key] = (lead, closed(shown[pick][0]), True)
            elif certainty_needed is None:
                missed[key] = (lead, f"確かさの基準が未設定（候補 {shown[pick][0]}）", True)
            elif certainty < certainty_needed:
                missed[key] = (lead, f"公式サイトの確かさが足りない（候補 {shown[pick][0]}、"
                                     f"{certainty:.2f}）", True)
            else:
                picked.append((lead, shown[pick][0], certainty))
        with ThreadPoolExecutor(max_workers=CHUNK) as pool:
            hits = list(pool.map(lambda p: find_feed(p[1], until - 30), picked))
        for (lead, site, certainty), hit in zip(picked, hits):
            key = _norm(lead.name)
            if hit is None:
                missed[key] = (lead, f"RSS も日付つきの記事一覧も読めない（{site}）",
                               time.monotonic() < until - 30)
                continue
            url, how, *extra = hit
            if len(added) >= max_add:
                missed[key] = (lead, "今週の上限に達したので次の回に", False)
            elif closed(url):
                missed[key] = (lead, closed(url), True)
            else:
                added.append(_entry(lead, url, how, extra[0] if extra else {}, certainty, now))
                hosts.add(_host(url))
        done = start + len(chunk)
    if bad >= 3 and not replies:
        raise ModelFailed(f"{settings['site_model']}: 返答の形が合わない")
    return added, missed, [c.name for c in [*unasked, *leads[done:]]]


# --------------------------------------------------------------------- run
def remove(names_: list[str]) -> list[dict]:
    """Take auto-added sources out of the roster and never propose them again.

    Only entries this module added (`auto`) are touched; a hand-added one is
    reported and left alone.
    """
    want = {_norm(n) for n in names_} - {""}
    entries = followed.roster()
    gone = [f for f in entries if f.get("auto") and _norm(f.get("org") or "") in want]
    hand = sorted({f["org"] for f in entries
                   if not f.get("auto") and _norm(f.get("org") or "") in want})
    if hand:
        print(f"discover: 手で足した行なので触らない: {', '.join(hand)}")
    if not gone:
        return []
    state = followed.load_state()
    rejected = state.setdefault("rejected", {})
    for f in gone:
        rejected[_norm(f["org"])] = {"name": f["org"], "url": f["url"],
                                     "at": _now().isoformat(timespec="seconds")}
    state["added"] = [f for f in state.get("added", []) if _norm(f.get("org") or "") not in want]
    followed.save_state(state)
    return gone


def run(dry_run: bool = False, force: bool = False, max_add: int = MAX_ADD) -> dict:
    state = followed.load_state()
    now = _now()
    if not force and not due(state):
        print(f"discover: 前回 {state.get('last_run', '')[:10]} から6日経っていないので見送り")
        return {"skipped": "not due"}
    if not force and too_close_to_full_run(now):
        print("discover: 次の全収集まで45分を切っているので見送り")
        return {"skipped": "full run soon"}
    neurons = discover_ai.allowance()
    if neurons < MIN_NEURONS:
        print(f"discover: Workers AI の今日の無料枠の残りが {max(0, neurons):.0f} neurons なので見送り")
        return {"skipped": "no allowance"}
    try:
        return _search(state, now, neurons, dry_run, max_add)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, ModelFailed) else type(exc).__name__
        if not dry_run:
            kept = followed.load_state()
            kept["failed"] = {"at": now.isoformat(timespec="seconds"), "reason": reason[:300]}
            followed.save_state(kept)
        print(f"discover: 検索に失敗した（{reason}）。次の回にやり直す")
        if not isinstance(exc, ModelFailed):
            raise
        return {"failed": reason}


def _search(state: dict, now: datetime, neurons: float, dry_run: bool, max_add: int) -> dict:
    started = time.monotonic()
    settings = discover_ai.settings()
    unset = settings["certainty"] is None
    models = discover_ai.Models(neurons)
    known = followed.followed()
    if not unset:
        state["tried"] = {k: v for k, v in state.get("tried", {}).items() if not v.get("unset")}
    leads = Leads(known, state, now)
    notes: dict[str, Any] = {}

    heads = headlines(now)
    reading = Reading(heads, models, max(neurons - PICK_RESERVE, neurons / 2),
                      started + HEADLINES_S)
    if reading.batches:
        reading.one(reading.batches[0])
    rest = threading.Thread(target=reading.rest, daemon=True)
    rest.start()

    try:
        listed = providers()
    except Exception as exc:
        print(f"  discover: OpenRouter の提供元一覧を読めない（{type(exc).__name__}）")
        listed = []
    notes["providers"] = len(listed)
    answered: dict[str, int] = {}
    try:
        creators = bench_creators(started + BOARDS_S, answered)
    except Exception as exc:
        print(f"  discover/bench: {type(exc).__name__}: {str(exc)[:120]}")
        creators = {}
    notes["boards"] = answered
    rest.join()
    if reading.failed:
        raise reading.failed
    if reading.bad and not reading.reads:
        raise ModelFailed(f"{discover_ai.GEMMA}: 返答の形が合わない")
    notes["headlines"], notes["unread"] = len(heads), reading.unread

    for c in creators.values():
        leads.add(c["name"] or c["logo"], f"bench:{c['site']}",
                  "順位表 " + ", ".join(c["boards"][:3])
                  + (f"（モデル: {', '.join(c['models'][:3])}）" if c["models"] else ""))
    _money_leads(leads, heads, reading.reads, models, settings)
    _mention_leads(leads, reading.reads, now)
    for p in listed:
        sites = policy_sites(p)
        lead = leads.found.get(_norm(p["name"]))
        if lead:
            lead.sites = list(dict.fromkeys([*lead.sites, *sites]))
        elif not any(_host(s) in known.hosts for s in sites):
            leads.add(p["name"], "providers", f"OpenRouter の推論提供元一覧に {p['name']} として載る",
                      sites=sites)
    for entry in state.get("missed", {}).values():
        if "carry" in entry:
            leads.add(entry["name"], entry["carry"]["via"], entry["evidence"], sites=entry["carry"]["sites"])

    ranked = leads.ranked()
    added, missed, left = look(ranked, known, models, settings, started + RUN_S, max_add, now)
    report = _report(now, added, missed, leads, left, notes, models.spent)
    print(report)
    if dry_run:
        print("discover: --dry-run なので名簿も状態も書き換えていない")
        return {"added": added, "missed": len(missed), "dry_run": True}

    stamp = now.isoformat(timespec="seconds")
    state = followed.load_state()
    state["added"] = state.get("added", []) + added
    tried = state.setdefault("tried", {})
    kept = {k: v for k, v in state.get("missed", {}).items()
            if ("carry" in v or now - datetime.fromisoformat(v["at"]) < RETRY_AFTER)
            and not known.has(v["name"])}
    for key, (lead, reason, remember) in missed.items():
        kept[key] = {"name": lead.name, "reason": reason, "evidence": lead.evidence, "at": stamp}
        if unset or not remember:
            kept[key]["carry"] = {"via": lead.via, "sites": lead.sites}
        if remember:
            tried[key] = {"at": stamp, "result": reason, "unset": unset}
    for key, (name, why, evidence) in leads.off.items():
        kept[key] = {"name": name, "reason": f"止めた発信元: {why}", "evidence": evidence, "at": stamp}
    for entry in added:
        kept.pop(_norm(entry["org"]), None)
        tried.pop(_norm(entry["org"]), None)
    state["missed"] = kept
    state["waiting"] = left
    state["notes"] = {**notes, "neurons": round(models.spent)}
    state["last_run"] = stamp
    state.pop("failed", None)
    followed.save_state(state)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"{now:%Y-%m-%d}.md").write_text(report, encoding="utf-8")
    return {"added": added, "missed": len(missed)}


def _money_leads(leads: Leads, heads: list[Headline], reads: dict, models: discover_ai.Models,
                 settings: dict) -> None:
    edited = [h for h in heads if h.edited and h.title in reads and reads[h.title][0]
              and any(not leads.known.has(n) for n in reads[h.title][0])]
    model = settings["subject_model"]
    if discover_ai.is_clef(model) and edited:
        try:
            said = models.money_clef(model, [h.title for h in edited])
        except BadReply as exc:
            print(f"  discover/headlines: {model} の返答の形が違うので使わない（{exc}）")
            return
        named = [(h, reads[h.title][0] if p >= 0.5 else []) for h, p in zip(edited, said)]
    else:
        named = [(h, reads[h.title][1]) for h in edited]
    for head, names in named:
        for name in names:
            leads.add(name, "headline:money", f"見出し: {head.title}")


def _mention_leads(leads: Leads, reads: dict, now: datetime) -> None:
    names: dict[str, str] = {}
    for companies, _ in reads.values():
        for name in companies:
            if len(_norm(name)) >= 2 and not leads.known.has(name):
                names.setdefault(_norm(name), name)
    corpus = _corpus(now) if names else []
    for name in names.values():
        near = [item for item in corpus if name.strip() in item[1]]
        n, sources = mentions(name, near)
        if n < CORPUS_MIN or len(sources) < CORPUS_SOURCES:
            continue
        titles = [t for t in reads if name in t][:2]
        leads.add(name, "mentions",
                  f"{CORPUS_DAYS}日で {n} 件（{', '.join(sorted(sources))}）"
                  + "".join(f" / {t}" for t in titles), count=n)


def _report(now: datetime, added: list[dict], missed: dict, leads: Leads, left: list[str],
            notes: dict, spent: float) -> str:
    lines = [f"【jev-radar】発信元の検索（{now:%Y-%m-%d}）", ""]
    for a in added:
        au = a["auto"]
        lines.append(f"- 追加: {a['name']}  {a['url']}")
        if a.get("post_dir"):
            lines.append(f"  記事の置き場: {a['post_dir']}")
        lines.append(f"  経路: {au['via']} / 読み方: {au['found']} / "
                     f"公式サイトの確かさ: {au['certainty']:.2f} / 根拠: {au['evidence']}")
    if not added:
        lines.append("- 追加なし")
    for lead, reason, _ in missed.values():
        lines.append(f"- 追加せず: {lead.name}（{reason}）")
    for name, why, _ in leads.off.values():
        lines.append(f"- 追加せず: {name}（止めた発信元: {why}）")
    lines += ["", f"候補 {len(leads.found)}、まだ調べていない {len(left)}、"
                  f"Workers AI {spent:.0f} neurons、{json.dumps(notes, ensure_ascii=False)}"]
    return "\n".join(lines)


def measure(path: Path) -> dict:
    labelled = json.loads(path.read_text(encoding="utf-8"))
    wikidata = Wikidata()

    def candidates_of(case: dict) -> list[tuple[str, str]]:
        given = wikidata.sites_of([case["name"]])[case["name"]] or []
        urls = usable([*case.get("answer", [])[:1], *case.get("others", []), *given])
        texts = pages(urls)
        return [(u, texts[u]) for u in sorted(texts)]

    clef = ("@cf/cloudflare/clef", "@cf/cloudflare/clef-flash")
    report = discover_ai.measure(labelled, candidates_of, (discover_ai.GEMMA, *clef),
                                 (discover_ai.GEMMA, *clef))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report
