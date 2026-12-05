"""Find organisations the radar does not follow yet, and follow their own feeds.

Until 2026-09-30 a company entered `config/org_feeds.json` when the owner
noticed it and asked. QuiverAI is the case that ended that: its Arrow 2 Telos
topped Design Arena's SVG board, and nothing the radar still reads had named
the company once.

Two ways in, both read weekly:

  bench   Four boards. Design Arena and Artificial Analysis carry each row's
          developer as a logo file; arena.ai (LMArena until 2026) writes it as
          "Lab · License" under the model name; OpenRouter's public model list
          (/api/v1/models) names it in the model id and dates each model. Pages
          are read with a plain headless browser (no profile, no disguise);
          Design Arena's robots.txt closes /api/, so its API is not used.
          Vals, LiveBench, Scale SEAL and Epoch were looked at on 2026-09-30
          and left out: they rank the frontier labs already followed.
  gpt     One ChatGPT conversation asks which organisations announced a model or
          product in the past week and are not on the list; a second resolves
          the names that carry no web address. The owner's own signed-in
          ChatGPT, through the radar's CDP Chrome, as the digest is sent.
  data    Organisations the radar's own collection keeps naming (2026-10-04).
          The two ways above find model developers and this week's launches,
          so a company that matters to AI without topping a board or launching
          a model in a given week - Palantir, Samsung, Harvey - was never
          proposed, while 9, 11 and 16 collected items named them. ChatGPT
          names the organisations in the week's relevant headlines; this
          module counts each name in titles and bodies itself, and only a
          name at CORPUS_MIN items from CORPUS_SOURCES sources is a lead. The
          count is the evidence, ChatGPT only reads the names off.

Whatever a name came from, it is added only when this module itself read a
feed (or an index of dated posts) on that organisation's site. ChatGPT's URLs
are leads, not facts: an address that does not answer with posts is dropped.
Each addition is marked `auto` in the roster, and the week's list goes to the
owner as its own ChatGPT conversation so that anything unwanted can be taken
out. Nothing here calls Jev; the new feeds' posts are judged like any other.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .paths import CONFIG, OUT, STATE

STATE_FILE = STATE / "discover.json"
REPORT_DIR = OUT / "discover"
ROSTER = CONFIG / "org_feeds.json"
UA = {"User-Agent": "jev-radar/1.0"}
DUE_AFTER = timedelta(days=6)
GPT_NEWS_MAX = 3        # of those, how many may rest on the news question alone
MAX_ADD = 10            # a week's additions; the rest wait for the next week
RETRY_AFTER = timedelta(days=56)   # a name that yielded no feed is asked again after this
CORPUS_DAYS = 28        # data: the window the mentions are counted over
CORPUS_MIN = 4          # items naming the organisation in that window
CORPUS_SOURCES = 2      # from at least this many sources, so one feed's habit is not a trend
HEADLINE_RELEVANCE = 0.5   # the week's headlines handed to ChatGPT: about 700, 36k characters
HEADLINES_MAX = 700
INDEX_PATHS = ("/blog", "/news", "/research", "/changelog", "/updates")
INDEX_MIN = 3
FRESH_DAYS = 180        # a feed whose newest post is older than this is a dead blog

DA_INDEX = "https://www.designarena.ai/leaderboard"
ARENA_INDEX = "https://arena.ai/leaderboard"
OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"
# Not developers: OpenRouter's own router and its unnamed trial models.
OPENROUTER_SKIP = {"openrouter", "stealth", "switchpoint"}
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


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").casefold())


def _host(url: str) -> str:
    return urllib.parse.urlparse(url or "").netloc.lower().removeprefix("www.")


JST = timezone(timedelta(hours=9))


def _now() -> datetime:
    return datetime.now(JST)


# -------------------------------------------------------------------- state
def _load() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def due(state: dict | None = None) -> bool:
    last = (state if state is not None else _load()).get("last_run")
    return not last or _now() - datetime.fromisoformat(last) >= DUE_AFTER


# ------------------------------------------------------------ what we know
def _roster() -> tuple[list[dict], bytes]:
    raw = ROSTER.read_bytes()
    return json.loads(raw.decode("utf-8")), raw


def known() -> tuple[set[str], set[str]]:
    """Organisation names (normalised) and hosts the radar already follows."""
    from . import orgs
    feeds, _ = _roster()
    names = {_norm(f.get("org") or "") for f in feeds} | {_norm(f.get("name") or "") for f in feeds}
    for o in orgs.load():
        names |= {_norm(o.get("label") or ""), _norm(o.get("key") or "")}
        names |= {_norm(a) for a in o.get("aliases") or []}
    hosts = {_host(f.get("url") or "") for f in feeds}
    for f in feeds:
        hosts |= {_host(u) for u in f.get("extra_urls") or []}
    names.discard("")
    hosts.discard("")
    return names, hosts


def _is_known(name: str, names: set[str]) -> bool:
    n = _norm(name)
    if not n:
        return True
    if n in names:
        return True
    # "quiverai" against "quiver", "openai" against "openairesearch": the
    # shorter must be a real word, not two letters that happen to match, and
    # it must start the longer one. Anywhere inside was the rule until
    # 2026-10-05, and it called Intel followed for "Physical Intelligence" and
    # Intuit for "SB Intuitions".
    return any(min(len(k), len(n)) >= 5 and (n.startswith(k) or k.startswith(n))
               for k in names)


# ------------------------------------------------------------------- bench
def _logo_key(src: str) -> str:
    stem = src.rsplit("/", 1)[-1].split("?")[0].rsplit(".", 1)[0]
    return re.sub(r"(?i)[-_]?(logo|transparent|sparkle|logotransparent)\b", "", stem).strip("-_") or stem


def bench_creators() -> dict[str, dict]:
    """Every developer on the two leaderboards, keyed by site and logo file."""
    from playwright.sync_api import sync_playwright

    found: dict[str, dict] = {}

    def take(site: str, board: str, imgs: list[list[str]], marker: str, alt_is_org: bool) -> None:
        for alt, src in imgs:
            if marker not in src:
                continue
            if _logo_key(src).replace("-", "") in ("designarena", "artificialanalysis"):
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
            try:
                page.goto(url, wait_until="networkidle")
                page.wait_for_timeout(1500)
                return page.eval_on_selector_all(
                    "img", "els => els.map(e => [e.alt || '', e.getAttribute('src') || ''])")
            except Exception as exc:
                print(f"  discover: {url} を読めない（{type(exc).__name__}）")
                return []

        try:
            try:
                page.goto(DA_INDEX, wait_until="networkidle")
                boards = sorted({h for h in page.eval_on_selector_all(
                    "a", "els => els.map(e => e.href)")
                    if re.fullmatch(r"https://www\.designarena\.ai/leaderboard/[a-z0-9-]+", h)})
            except Exception as exc:
                print(f"  discover: Design Arena の一覧を読めない（{type(exc).__name__}）")
                boards = []
            for b in boards:
                take("designarena", b.rsplit("/", 1)[-1], imgs_of(b), "/model-logos/", False)
            for b in AA_BOARDS:
                take("artificialanalysis", b.split("artificialanalysis.ai/", 1)[-1],
                     imgs_of(b), "/img/logos/", True)
            arena = _arena(page, found)
        finally:
            browser.close()
    router = _openrouter(found)
    print(f"  discover/bench: Design Arena {len(boards)} 部門、Artificial Analysis "
          f"{len(AA_BOARDS)} 部門、arena.ai {arena} 部門、OpenRouter {router} モデルから開発元 {len(found)}")
    return found


# A board row reads "<model>" then "<Lab> · <licence>"; the lab is the only
# line of that shape whose right side is a licence word.
_ARENA_LAB = re.compile(r"(.{2,60}?) · (Proprietary|Open Source|Open|Apache.*|MIT|"
                        r"Llama.*|Gemma.*|CC.*|Other|.*[Ll]icen[cs]e.*)")


def _arena(page: Any, found: dict[str, dict]) -> int:
    try:
        page.goto(ARENA_INDEX, wait_until="networkidle")
        boards = sorted({h.rstrip("/") for h in page.eval_on_selector_all(
            "a", "els => els.map(e => e.href)")
            if h.startswith(ARENA_INDEX + "/") and not h.endswith("/pareto")} - {ARENA_INDEX})
    except Exception as exc:
        print(f"  discover: arena.ai の一覧を読めない（{type(exc).__name__}）")
        return 0
    for b in boards:
        try:
            page.goto(b, wait_until="networkidle")
            page.wait_for_timeout(1500)
            lines = [x.strip() for x in page.inner_text("body").splitlines() if x.strip()]
        except Exception as exc:
            print(f"  discover: {b} を読めない（{type(exc).__name__}）")
            continue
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
    return len(boards)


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


def find_feed(site: str | None, leads: list[str]) -> tuple | None:
    """(url, how[, roster keys]) for a live feed or dated index on the organisation's own site."""
    tried: set[str] = set()

    def ok(url: str) -> bool:
        if not url or url in tried:
            return False
        tried.add(url)
        return _fresh_feed(_fetch(url)) > 0

    for u in leads:
        if u and ok(u):
            return u, "feed named by ChatGPT, read here"
    pages = [u for u in leads if u] + ([site] if site else [])
    for p in pages:
        html = _fetch(p)
        for tag in _ALT.findall(html or ""):
            m = _HREF.search(tag)
            if m and ok(urllib.parse.urljoin(p, m.group(1))):
                return urllib.parse.urljoin(p, m.group(1)), f"feed linked from {p}"
    if site:
        root = f"{urllib.parse.urlparse(site).scheme or 'https'}://{urllib.parse.urlparse(site).netloc}"
        for path in FEED_PATHS:
            if ok(root + path):
                return root + path, "feed at a common path"
    # No feed: an index page whose own links lead to dated posts. A home page
    # read this way yields whatever it links to - on the 2026-09-30 trial, Prime
    # Intellect's and LucidQuery's "posts" were their status pages and Upstage's
    # was its pricing - so the usual blog paths are tried before the bare site,
    # and an index needs INDEX_MIN dated links, not one.
    cutoff = _now() - timedelta(days=FRESH_DAYS)
    if site:
        root = f"{urllib.parse.urlparse(site).scheme or 'https'}://{urllib.parse.urlparse(site).netloc}"
        guesses = [root + p for p in INDEX_PATHS]
        pages = [u for u in leads if u] + guesses + [site]
    for p in dict.fromkeys(pages):
        d = _post_dir(p, cutoff)
        if d:
            return p, "index with dated posts", {"post_dir": d}
    return None


def _post_dir(index: str, cutoff: datetime) -> str | None:
    """The directory whose direct children are this index's dated posts.

    An index links its whole site, and on 2026-09-30 the auto-added indexes
    delivered their own listing (Sharpa's "News"), its language copies
    (Manus /de/blog, /fr/blog), category pages (ElevenLabs), privacy and
    pricing pages. Posts cluster in one directory; the rest are scattered.
    So each directory with INDEX_MIN links is read on its own and the one
    with the most dated posts wins. The site root is never one: posts that
    sit there cannot be told apart from the site's own pages.
    """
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
        if d == "/" or links < INDEX_MIN:
            continue
        try:
            n = len(org_blogs._one({"url": index, "name": _host(index), "org": _host(index),
                                    "post_dir": d}, cutoff))
        except Exception:
            continue
        if n > best_n:
            best, best_n = d, n
    return best if best_n >= INDEX_MIN else None


# ----------------------------------------------------------------- ChatGPT
_JSON_OBJ = re.compile(r"\{[^{}]*\}")


def _objects(text: str) -> list[dict]:
    out = []
    for m in _JSON_OBJ.finditer(text or ""):
        try:
            out.append(json.loads(m.group(0)))
        except ValueError:
            continue
    return out


def _ask(prompts: list[str]) -> list[str]:
    """Each prompt in its own new ChatGPT conversation; the replies, in order.

    Stops at a challenge or a blocking dialog and returns what it has: a
    missing reply means this week's leads from that question are skipped.
    """
    from playwright.sync_api import sync_playwright

    from . import chatgpt as g
    from .lock import profile_busy

    replies: list[str] = []
    with profile_busy() as got:
        if not got:
            print("  discover/gpt: ブラウザが空かないので ChatGPT は今回見送る")
            return replies
        started = None
        if not g._port_open(g.CDP_DEFAULT):
            started = g._start_chrome(g.CDP_DEFAULT)
            if started is None:
                print("  discover/gpt: Chrome を起動できない")
                return replies
        with sync_playwright() as pw:
            _, page = g._attach(pw, g.CDP_DEFAULT)
            page.set_default_timeout(45_000)
            try:
                for prompt in prompts:
                    # One reload before giving up. The first live run on
                    # 2026-09-30 02:36 found no composer, and no Jev pick was
                    # logged, so the page had no elements at all yet; the same
                    # steps a minute later found it at once.
                    for attempt in (1, 2):
                        page.goto(g.HOME, wait_until="domcontentloaded")
                        page.wait_for_timeout(g.SETTLE_MS * attempt)
                        if g._challenged(page) or g._blocked(page):
                            break
                        try:
                            g._compose(page, prompt)
                            break
                        except g.NotSignedIn:
                            if attempt == 2:
                                raise
                    if g._challenged(page) or g._blocked(page) or not g._fresh(page):
                        print("  discover/gpt: 確認画面か入力できない状態なので止めた")
                        break
                    g._send(page)
                    replies.append(_wait_reply(page, g))
            except Exception as exc:
                REPORT_DIR.mkdir(parents=True, exist_ok=True)
                shot = REPORT_DIR / f"gpt-failed-{_now():%Y%m%d-%H%M}.png"
                try:
                    page.screenshot(path=str(shot))
                except Exception:
                    shot = None
                print(f"  discover/gpt: {len(replies) + 1} 問目で止まった（{type(exc).__name__}: "
                      f"{str(exc)[:100]}）画面: {shot}")
            finally:
                page.close()
                g._stop_chrome(started)
    return replies


def _wait_reply(page: Any, g: Any, limit_s: int = 900) -> str:
    t0, last, stable = time.time(), "", 0
    while time.time() - t0 < limit_s:
        page.wait_for_timeout(5000)
        msgs = page.query_selector_all(g.ASSISTANT)
        txt = msgs[-1].inner_text() if msgs else ""
        if txt and page.query_selector(g.STOP) is None and txt == last:
            stable += 1
            if stable >= 3:
                return txt
        else:
            stable = 0
        last = txt
    return last


def _news_prompt(names_shown: list[str], since: datetime) -> str:
    return (
        "ウェブを検索して調べてください。\n\n"
        f"{since:%Y-%m-%d} から今日までの間に、新しい AI モデル・AI プロダクト・AI の研究成果を"
        "公式に発表した組織（企業・研究所・大学の研究室）を挙げてください。"
        "大手だけでなく、小さな会社やスタートアップ、特定分野（画像・動画・音声・SVG・3D・"
        "デザイン・コード・ロボティクスなど）の専門企業を重視してください。\n\n"
        "次の組織は既に追っているので除外してください:\n"
        + ", ".join(names_shown) + "\n\n"
        "各組織を1行1つの JSON で、説明文なしで出力してください。キーは次の通り。\n"
        '{"name": "組織名", "what": "発表したもの（一言）", "official_site": "公式サイトURL", '
        '"blog_url": "公式のブログ・ニュース・更新履歴のURL（無ければ null）", '
        '"feed_urls": ["RSS/Atom のURL（確認できたものだけ）"], "evidence_url": "発表の一次情報URL"}\n'
        "確認できない URL は推測せず null にしてください。15〜30組織。"
    )


def _resolve_prompt(cands: list[dict]) -> str:
    lines = [f"- {c['label']}" + (f"（例: {', '.join(c['models'][:3])}）" if c.get("models") else "")
             for c in cands]
    return (
        "ウェブを検索して調べてください。\n\n"
        "次の AI 関連の組織（またはモデルの開発元。ロゴのファイル名から取った仮の名前もあります）"
        "について、公式サイトと、公式のブログ・ニュース・更新履歴のページ、その RSS/Atom を調べてください。\n\n"
        + "\n".join(lines) + "\n\n"
        "各組織を1行1つの JSON で、説明文なしで出力してください。キーは次の通り。\n"
        '{"query": "上の一覧の名前そのまま", "name": "正式な組織名", "official_site": "URL", '
        '"blog_url": "URL か null", "feed_urls": ["確認できたものだけ"]}\n'
        "確認できない URL は推測せず null にしてください。組織を特定できないものは name を null にしてください。"
    )


def _mentions_prompt(titles: list[str], names_shown: list[str]) -> str:
    return (
        "ウェブを検索して調べてください。\n\n"
        "次は今週集めた AI 関連の記事の見出しです。見出しに名前が出てくる組織（企業・研究所・大学・"
        "政府機関）を挙げてください。大手か小さいかは問いません。製品名やモデル名しか出ていない場合は"
        "その開発元を挙げてください。人名・国名・地名は除きます。\n\n"
        "次の組織は既に追っているので除外してください:\n"
        + ", ".join(names_shown) + "\n\n"
        "見出し:\n" + "\n".join(f"- {t}" for t in titles) + "\n\n"
        "各組織を1行1つの JSON で、説明文なしで出力してください。キーは次の通り。\n"
        '{"name": "組織名（見出しに出てくる表記）", "official_site": "公式サイトURL", '
        '"blog_url": "公式のブログ・ニュース・更新履歴のURL（無ければ null）", '
        '"feed_urls": ["RSS/Atom のURL（確認できたものだけ）"]}\n'
        "確認できない URL は推測せず null にしてください。"
    )


def _headlines(now: datetime) -> list[str]:
    """The week's titles the judge found relevant, newest first."""
    from . import store
    from .collect import ITEM_SOURCES
    since = (now - timedelta(days=7)).astimezone(timezone.utc).isoformat(timespec="seconds")
    marks = ",".join("?" * len(ITEM_SOURCES))
    with store.connect() as conn:
        rows = conn.execute(
            f"""SELECT i.title FROM items i JOIN verdicts v ON v.item_id = i.id
                 WHERE i.posted_at >= ? AND v.relevance >= ? AND i.title IS NOT NULL
                   AND i.source IN ({marks})
                 ORDER BY i.posted_at DESC LIMIT ?""",
            (since, HEADLINE_RELEVANCE, *ITEM_SOURCES, HEADLINES_MAX)).fetchall()
    return list(dict.fromkeys(" ".join(r[0].split())[:200] for r in rows))


def _corpus(now: datetime) -> list[tuple[str, str]]:
    """(source, title + body) for every item in the counting window."""
    from . import store
    from .collect import ITEM_SOURCES
    since = (now - timedelta(days=CORPUS_DAYS)).astimezone(timezone.utc).isoformat(timespec="seconds")
    marks = ",".join("?" * len(ITEM_SOURCES))
    with store.connect() as conn:
        return [(r[0], f"{r[1] or ''}\n{r[2] or ''}") for r in conn.execute(
            f"""SELECT source, title, body FROM items
                 WHERE posted_at >= ? AND source IN ({marks})""",
            (since, *ITEM_SOURCES))]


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


# --------------------------------------------------------------------- run
REPLY_SEP = "\n\n=====\n\n"


def _add(entries: list[dict]) -> None:
    feeds, raw = _roster()
    _write_roster(feeds + entries, raw)


def _write_roster(feeds: list[dict], raw: bytes) -> None:
    """The roster keeps whatever line endings it had (CRLF on 2026-09-30)."""
    text = json.dumps(feeds, ensure_ascii=False, indent=2)
    if b"\r\n" in raw:
        text = text.replace("\n", "\r\n")
    ROSTER.write_bytes(text.encode("utf-8") + (b"\r\n" if raw.endswith(b"\r\n") else b""))


def remove(names_: list[str]) -> list[dict]:
    """Take auto-added sources out of the roster and never propose them again.

    Only entries this module added (`auto`) are touched; a hand-added one is
    reported and left alone.
    """
    feeds, raw = _roster()
    want = {_norm(n) for n in names_}
    gone = [f for f in feeds if f.get("auto") and _norm(f.get("org") or "") in want]
    hand = [f["org"] for f in feeds if not f.get("auto") and _norm(f.get("org") or "") in want]
    if hand:
        print(f"discover: 手で足した行なので触らない: {', '.join(hand)}")
    if not gone:
        return []
    _write_roster([f for f in feeds if f not in gone], raw)
    state = _load()
    rej = state.setdefault("rejected", {})
    for f in gone:
        rej[_norm(f["org"])] = {"name": f["org"], "url": f["url"],
                                "at": _now().isoformat(timespec="seconds")}
    _save(state)
    return gone


def run(dry_run: bool = False, force: bool = False, use_gpt: bool = True,
        send: bool = False, replay: str | None = None, max_add: int = MAX_ADD,
        note: str = "") -> dict:
    state = _load()
    if not force and not due(state):
        print(f"discover: 前回 {state.get('last_run', '')[:10]} から6日経っていないので見送り")
        return {"skipped": True}
    now = _now()
    names, hosts = known()
    tried = state.setdefault("tried", {})

    rejected = state.get("rejected", {})

    def fresh_try(name: str) -> bool:
        if _norm(name) in rejected:
            return False    # the owner took it out
        t = tried.get(_norm(name))
        return not t or now - datetime.fromisoformat(t["at"]) >= RETRY_AFTER

    # 1. bench: developers never seen on a board and not already followed
    seen = state.setdefault("bench_seen", {})
    leads: dict[str, dict] = {}
    try:
        creators = bench_creators()
    except Exception as exc:
        print(f"  discover/bench: {type(exc).__name__}: {str(exc)[:120]}")
        creators = {}
    for key, c in creators.items():
        first = key not in seen
        seen.setdefault(key, now.isoformat(timespec="seconds"))
        label = c["name"] or c["logo"]
        if _is_known(label, names) or not fresh_try(label):
            continue
        if first or not tried.get(_norm(label)):
            leads[_norm(label)] = {"label": label, "via": f"bench:{c['site']}",
                                   "models": c["models"], "evidence": ", ".join(c["boards"][:3]),
                                   "site": None, "feeds": []}

    # 2. gpt: this week's announcements, and addresses for the names without one
    if use_gpt:
        shown = sorted({f.get("org") for f in _roster()[0] if f.get("org")})
        unresolved = [v for v in leads.values() if not v["site"]][:40]
        # Asked in this order; a reply is looked up by its question, since the
        # resolve question is only asked when there is something to resolve.
        asked = {"news": _news_prompt(shown, now - timedelta(days=7))}
        titles = _headlines(now)
        if titles:
            asked["data"] = _mentions_prompt(titles, shown)
        if unresolved:
            asked["resolve"] = _resolve_prompt(unresolved)
        if replay:
            # Answers already given this week, read back instead of asked again.
            replies = Path(replay).read_text(encoding="utf-8").split(REPLY_SEP)
        else:
            replies = _ask(list(asked.values()))
        reply = dict(zip(asked, replies))
        # Kept whole: the URLs an addition rests on can be traced back to them.
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        (REPORT_DIR / f"{now:%Y-%m-%d}-gpt.txt").write_text(
            "\n\n=====\n\n".join(replies), encoding="utf-8")
        for o in _objects(reply.get("news", "")):
            name = o.get("name") or ""
            if not name or _is_known(name, names) or not fresh_try(name):
                continue
            feeds = [u for u in [o.get("blog_url"), *(o.get("feed_urls") or [])] if u]
            lead = leads.get(_norm(name))
            if lead:
                # On a board and in this week's news: the strongest lead there is.
                lead["news"] = o.get("evidence_url") or ""
                if lead["label"] == lead["label"].lower():
                    lead["label"] = name    # a board's slug ("prism-ml") gives way to the name
                lead["site"] = lead["site"] or o.get("official_site")
                lead["feeds"] = lead["feeds"] or feeds
                continue
            leads[_norm(name)] = {
                "label": name, "via": "gpt:news", "models": [o.get("what") or ""],
                "evidence": o.get("evidence_url") or "", "site": o.get("official_site"),
                "feeds": feeds}
        # data: a name read off the headlines is a lead only on this module's own count.
        corpus = _corpus(now) if reply.get("data") else []
        for o in _objects(reply.get("data", "")):
            name = (o.get("name") or "").strip()
            if not name or _is_known(name, names) or not fresh_try(name):
                continue
            n, srcs = mentions(name, corpus)
            if n < CORPUS_MIN or len(srcs) < CORPUS_SOURCES:
                continue
            evidence = f"{CORPUS_DAYS}日で {n} 件（{', '.join(sorted(srcs))}）"
            feeds = [u for u in [o.get("blog_url"), *(o.get("feed_urls") or [])] if u]
            lead = leads.get(_norm(name))
            if lead:
                lead["count"] = n
                lead["site"] = lead["site"] or o.get("official_site")
                lead["feeds"] = lead["feeds"] or feeds
                if lead["via"] == "gpt:news":
                    # Named in the collection as well: not a news-only lead.
                    lead["via"], lead["evidence"] = "data:mentions", f"{evidence} / {lead['evidence']}"
                continue
            leads[_norm(name)] = {"label": name, "via": "data:mentions", "models": [],
                                  "evidence": evidence, "count": n, "site": o.get("official_site"),
                                  "feeds": feeds}
        for o in _objects(reply.get("resolve", "")):
            lead = leads.get(_norm(o.get("query") or ""))
            if not lead or not o.get("name"):
                continue
            if _is_known(o["name"], names):
                leads.pop(_norm(o.get("query") or ""), None)
                continue
            lead["label"] = o["name"]
            lead["site"] = o.get("official_site")
            lead["feeds"] = [u for u in [o.get("blog_url"), *(o.get("feed_urls") or [])] if u]

    # 4. read each organisation's own site; add only what answered
    added, missed = [], []
    # Developers of models first. The first live run (2026-09-30) put news
    # ahead and filled all ten places from the ChatGPT question - a security
    # vendor, a carrier's English home page, an internal-comms tool - while
    # Perceptron and PrismML, on OpenRouter and in the same week's news, waited
    # behind them. So: on a board and in the news, then on a board, then names
    # the collection keeps repeating (counted, most mentions first), then news
    # alone (at most GPT_NEWS_MAX a week).
    def rank(kv: tuple[str, dict]) -> tuple[int, int]:
        via = kv[1]["via"].split(":")[0]
        return ({"bench": 0 if kv[1].get("news") else 1, "data": 2, "gpt": 3}.get(via, 4),
                -kv[1].get("count", 0))

    news_only = 0
    for norm, lead in sorted(leads.items(), key=rank):
        if len(added) >= max_add:
            break
        if lead["via"] == "gpt:news":
            if news_only >= GPT_NEWS_MAX:
                continue
            news_only += 1
        if lead["site"] and _host(lead["site"]) in hosts:
            continue
        if not lead["site"] and not lead["feeds"]:
            missed.append((lead, "公式サイトが分からない"))
            # Without ChatGPT nobody was asked, so the name stays open for next week.
            if use_gpt:
                tried[norm] = {"at": now.isoformat(timespec="seconds"), "result": "no site"}
            continue
        hit = find_feed(lead["site"], lead["feeds"])
        tried[norm] = {"at": now.isoformat(timespec="seconds"),
                       "result": hit[1] if hit else "no feed"}
        if not hit:
            missed.append((lead, "RSS も記事一覧も読めない"))
            continue
        url, how, *extra = hit
        added.append({
            "source_id": f"s_auto_{norm[:40]}", "kind": "org_blog", "name": lead["label"],
            "url": url, "org": lead["label"], "group_name": None, "enabled": 1,
            **(extra[0] if extra else {}),
            "auto": {"added": now.strftime("%Y-%m-%d"), "via": lead["via"],
                     "found": how, "evidence": lead["evidence"][:200]}})
        hosts.add(_host(url))
        names.add(norm)

    report = _report(now, added, missed, len(creators), len(leads))
    if note:
        report = note + "\n\n" + report
    print(report)
    if dry_run:
        print("discover: --dry-run なので名簿も状態も書き換えていない")
        return {"added": added, "missed": len(missed), "dry_run": True}
    if added:
        _add(added)
    state["last_run"] = now.isoformat(timespec="seconds")
    _save(state)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"{now:%Y-%m-%d}.md").write_text(report, encoding="utf-8")
    if send and added:
        from . import chatgpt
        chatgpt.deliver([{"org": "discover", "slug": f"discover-{now:%Y%m%d}",
                          "label": "今週追加したソース", "n": len(added), "prompt": report}],
                        cdp=chatgpt.CDP_DEFAULT)
    return {"added": added, "missed": len(missed)}


def _report(now: datetime, added: list[dict], missed: list, n_creators: int, n_leads: int) -> str:
    lines = [f"【jev-radar】今週自動で追加したソース（{now:%Y-%m-%d}）", "",
             "これは記録です。要らないものがあれば、その名前を Claude に伝えてください。", ""]
    if added:
        for a in added:
            au = a["auto"]
            lines.append(f"- {a['name']}  {a['url']}")
            lines.append(f"  見つけた経路: {au['via']} / 読み方: {au['found']}"
                         + (f" / 根拠: {au['evidence']}" if au["evidence"] else ""))
    else:
        lines.append("- 追加なし")
    lines += ["", f"順位表の開発元 {n_creators}、候補 {n_leads}、見送り {len(missed)}"]
    for lead, why in missed[:15]:
        lines.append(f"  見送り: {lead['label']}（{why}）")
    return "\n".join(lines)
