"""Official org blogs and tech reports - the old pipeline's `blogs` channel.

121 blogs across 75 organizations, from `src/radar/tables/org_feeds.json` (the research-radar
roster). Only 3 of them publish RSS, so this does what the old collector did:
fetch the index page, take same-domain links that look like articles, and keep
the recent ones.

This is the source that most directly feeds the company axis. Everything else
in the radar is other people talking about a company; this is the company itself.

Every item leaves here with a real publication date. The index states one for
about a fifth of them; for the rest the post itself is opened and asked. What
still will not say is dropped rather than shown undated, because an item with
no place on a timeline cannot be judged recent, and this radar only reports
what is recent.
"""
from __future__ import annotations

import html
import json
import math
import os
import re
import sqlite3
from threading import Lock
import urllib.parse
from bisect import bisect_left
from collections import Counter, namedtuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

from .. import coverage, followed, store
from ..paths import CONFIG
from ..source_policy import NO_POST, NOT_POST_WORDS, is_github_release_url, is_known_non_article
from ..store import Item
from .base import Source, get_text

WORKERS = 8
PER_SOURCE_CAP = 8
# How many links on one index may be opened to ask about themselves, per run.
# The answers are cached, so this is a first-sight budget, not a per-run cost.
# It was 25 while only undated links were opened; now that every unknown link is
# opened - the page also carries the title and summary - 25 was spent on links
# the index had already dated, and the run yielded 44 items instead of 67.
MAX_PROBES = 60
MIN_LINKS = 5
_CACHE_LOCK = Lock()
_DIAGNOSTIC_LIMIT = 150
UNREAD_AFTER = timedelta(days=3)
NAMED_UNDATED_CAP = 500
RULES = 1
SITE_DAYS = 30
LOOK_BACK_RUNS = 4
OWN, BORROWED, NONE = 1, 0, -1

MONTHS = ("january february march april may june july august september "
          "october november december").split()
MON3 = [m[:3] for m in MONTHS]
MON_RX = "|".join(MON3)

# Blog indexes date things in every format there is. ISO alone matched nothing
# across 121 sites, which is why the first run kept only undated links.
DATE_RXS = (
    re.compile(r"(?P<y>(?:19|20)\d{2})[-/](?P<m>0?[1-9]|1[0-2])[-/](?P<d>0?[1-9]|[12]\d|3[01])(?!\d)"),
    re.compile(r"(?<!\d)(?P<m>0?[1-9]|1[0-2])/(?P<d>0?[1-9]|[12]\d|3[01])/(?P<y>(?:19|20)\d{2})"),
    re.compile(rf"(?P<mon>{MON_RX})[a-z]*\.?\s+(?P<d>\d{{1,2}}),?\s+(?P<y>(?:19|20)\d{{2}})", re.I),
    re.compile(rf"(?P<d>\d{{1,2}})\s+(?P<mon>{MON_RX})[a-z]*\.?,?\s+(?P<y>(?:19|20)\d{{2}})", re.I),
    re.compile(r"(?P<y>(?:19|20)\d{2})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日"),
)
DATE_RX = DATE_RXS[0]
DOT_DATE = re.compile(r"(?<![\d.])(?P<y>20\d{2})\.\s?(?P<m>0?[1-9]|1[0-2])\.\s?"
                      r"(?P<d>0?[1-9]|[12]\d|3[01])(?![\d]|\.\d)")
COMPACT_DATE = re.compile(
    r"(?<![0-9A-Za-z])(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?![0-9A-Za-z])")


def _line_starts(html: str) -> list[int]:
    return [0, *(m.end() for m in re.finditer("\n", html))]


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []
        self._label = ""
        self._by = ""
        self.named_by: list[tuple[int, list[str]]] = []

    def handle_starttag(self, tag, attrs):
        ad = {k: (v or "") for k, v in attrs}
        if tag == "a" and ad.get("href"):
            self._href = ad["href"]
            self._text = []
            self._label = ad.get("aria-label") or ad.get("title") or ""
            self._by = ad.get("aria-labelledby") or ""

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            # Join with a space, not "": a card's headline and its excerpt are
            # separate text nodes, and concatenating them welds the last word of
            # one to the first of the next ("...benchmarkHow two API settings").
            text = re.sub(r"\s+", " ", " ".join(self._text)).strip()
            # A card whose link wraps only an image, with the headline outside
            # it, still names the post in `aria-label` (FAR.AI and LucidQuery,
            # 2026-10-06: every post link was empty, so none was read).
            text = text or re.sub(r"\s+", " ", self._label).strip()
            if not text and self._by:
                self.named_by.append((len(self.links), self._by.split()))
            self.links.append((self._href, text.strip(" ·|-↗→»")))
            self._href = None


def _same_domain(a: str, b: str) -> bool:
    a = a.lower().removeprefix("www.")
    b = b.lower().removeprefix("www.")
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def _date_in(*texts: str) -> str | None:
    for t in texts:
        for rx in DATE_RXS:
            m = rx.search(t or "")
            if not m:
                continue
            g = m.groupdict()
            try:
                mon = (MON3.index(g["mon"][:3].lower()) + 1 if g.get("mon")
                       else int(g["m"]))
                return f"{int(g['y']):04d}-{mon:02d}-{int(g['d']):02d}T00:00:00+00:00"
            except (ValueError, TypeError, KeyError):
                continue
    return None


_ADDRESS_ATTR = re.compile(
    r"""(?i)(?:href|src|srcset|poster|action|style)\s*=\s*("[^"<>]*"|'[^'<>]*')""")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_BEFORE_YEAR, _AFTER_YEAR = 60, 20


def _page_dates(html: str) -> list[tuple[int, str, bool]]:
    found: list[tuple[int, str, bool]] = []
    for m in re.finditer(r'(?:datetime|data-date|content)="([^"]{8,40})"', html):
        iso = _sane(_date_in(m.group(1)))
        if iso:
            found.append((m.start(), iso, True))
    addresses = [m.span(1) for m in _ADDRESS_ATTR.finditer(html)]
    starts = [a for a, _ in addresses]
    windows: list[list[int]] = []
    for m in _YEAR.finditer(html):
        low, high = max(0, m.start() - _BEFORE_YEAR), m.start() + _AFTER_YEAR
        if windows and low <= windows[-1][1]:
            windows[-1][1] = high
        else:
            windows.append([low, high])
    for rx in DATE_RXS:
        for low, high in windows:
            for m in rx.finditer(html, low, high):
                i = bisect_left(starts, m.start())
                if i and m.start() < addresses[i - 1][1]:
                    continue
                iso = _sane(_date_in(m.group(0)))
                if iso:
                    found.append((m.start(), iso, False))
    found.sort()
    return found


LABEL_RUNS = 3
LABEL_CHARS = 30
CARD_DAYS = 3
_VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
_IMPLIED = {"li": ({"li"}, {"ul", "ol"}), "dt": ({"dt", "dd"}, {"dl"}),
            "dd": ({"dt", "dd"}, {"dl"}), "tr": ({"tr"}, {"table"}),
            "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}),
            "p": ({"p"}, {"div", "li", "td", "section", "article"})}


class _Node:
    __slots__ = ("tag", "cls", "start", "end", "parent", "content")

    def __init__(self, tag: str, cls: str, start: int, parent: "_Node | None") -> None:
        self.tag, self.cls, self.start, self.end = tag, cls, start, start
        self.parent = parent
        self.content: list = []

    def children(self) -> list["_Node"]:
        return [c for c in self.content if isinstance(c, _Node)]

    def text(self) -> str:
        out, todo = [], [self]
        while todo:
            item = todo.pop()
            if isinstance(item, str):
                out.append(item)
            else:
                todo.extend(reversed(item.content))
        return " ".join(out)


class _Tree(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        # line -> absolute offset, so getpos() can be turned into an index.
        self._lines = _line_starts(html)
        self.root = _Node("", "", 0, None)
        self._open = [self.root]
        self.anchors: list[tuple[_Node, str]] = []
        self.code: list[_Node] = []
        self.ids: dict[str, _Node] = {}
        self.feed(html)
        self.close()
        for node in self._open:
            node.end = len(html)

    def _offset(self) -> int:
        line, col = self.getpos()
        return (self._lines[line - 1] if line - 1 < len(self._lines) else 0) + col

    def _shut(self, index: int, at: int) -> None:
        for node in self._open[index:]:
            node.end = at
        del self._open[index:]

    def handle_starttag(self, tag, attrs):
        ad = {k: (v or "") for k, v in attrs}
        at = self._offset()
        if tag in _IMPLIED:
            closes, within = _IMPLIED[tag]
            for i in range(len(self._open) - 1, 0, -1):
                if self._open[i].tag in within:
                    break
                if self._open[i].tag in closes:
                    self._shut(i, at)
                    break
        node = _Node(tag, ad.get("class", ""), at, self._open[-1])
        self._open[-1].content.append(node)
        if ad.get("id"):
            self.ids.setdefault(ad["id"], node)
        if tag == "a" and ad.get("href"):
            self.anchors.append((node, ad["href"]))
        if tag in ("script", "style"):
            self.code.append(node)
        if tag in _VOID:
            node.end = at + len(self.get_starttag_text() or "")
        else:
            self._open.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self._open) - 1, 0, -1):
            if self._open[i].tag == tag:
                self._shut(i, self._offset() + len(tag) + 3)
                return

    def handle_data(self, data):
        self._open[-1].content.append(data)


def _place(url: str) -> tuple[str, str]:
    u = urllib.parse.urlsplit(url)
    parts = ["#" if re.fullmatch(r"[0-9._-]+", part) else part
             for part in post_dir_of(url).split("/")]
    return u.netloc.lower().removeprefix("www."), "/".join(parts)


def _article_key(url: str) -> str:
    return url.split("://", 1)[-1]


def _labels(order: list[str], anchors: dict[str, list["_Node"]]) -> set[str]:
    def runs(key: str, ignored: set[str]) -> int:
        count, inside = 0, False
        for other in order:
            if other in ignored:
                continue
            count += other == key and not inside
            inside = other == key
        return count

    short = {key for key, nodes in anchors.items()
             if all(len(" ".join(n.text().split())) <= LABEL_CHARS for n in nodes)}
    first = {key for key in short if runs(key, set()) >= LABEL_RUNS}
    return {key for key in first if runs(key, first - {key}) >= LABEL_RUNS}


def _card_dates(home: str, html: str, links: list[tuple[str, str]]) -> dict[str, str]:
    tree = _Tree(html)
    dates = [d for d in _page_dates(html)
             if not any(n.start <= d[0] < n.end for n in tree.code)]
    positions = [d[0] for d in dates]
    wanted = {_article_key(u): u for u, _ in links}
    anchors: dict[str, list[_Node]] = {}
    below: dict[_Node, set[str]] = {}
    linked: dict[_Node, set[str]] = {}
    order: list[str] = []
    for node, href in tree.anchors:
        joined = urllib.parse.urldefrag(urllib.parse.urljoin(home, href))[0]
        key = _article_key(joined)
        up = node
        while up is not None and not href.startswith("#"):
            linked.setdefault(up, set()).add(key)
            up = up.parent
        if key not in wanted:
            continue
        anchors.setdefault(key, []).append(node)
        order.append(key)
        while node is not None:
            below.setdefault(node, set()).add(key)
            node = node.parent
    places = {key: _place(url) for key, url in wanted.items()}
    labels = _labels(order, anchors)

    def holds_another(parent: _Node, node: _Node, key: str, labels: set[str]) -> bool:
        if any(k != key and places[k] == places[key]
               for k in below.get(parent, set()) - labels):
            return True
        return any(c is not node and (c.tag, c.cls) == (node.tag, node.cls)
                   and linked.get(c, set()) - labels - {key} for c in parent.children())

    def card(key: str, anchor: _Node, labels: set[str]) -> list[tuple[int, str, bool]]:
        node = anchor
        while True:
            inside = dates[bisect_left(positions, node.start):
                           bisect_left(positions, node.end)]
            if len({d[1][:10] for d in inside}) > CARD_DAYS:
                return []
            if inside:
                return inside
            parent = node.parent
            if (parent is None or parent.tag in ("", "html", "body")
                    or holds_another(parent, node, key, labels)):
                return []
            node = parent

    if labels:
        taken = {d[0] for key, nodes in anchors.items() if key not in labels
                 for anchor in nodes for d in card(key, anchor, labels)}
        posts = set()
        for key in labels:
            cards = [found for anchor in anchors[key]
                     if (found := card(key, anchor, labels - {key}))]
            if cards and not any(d[0] in taken for found in cards for d in found):
                posts.add(key)
        labels = labels - posts

    found: dict[str, list[tuple[int, str]]] = {}
    sharing: dict[int, set[str]] = {}
    for key, nodes in anchors.items():
        if key in labels:
            continue
        for anchor in nodes:
            inside = card(key, anchor, labels)
            if inside:
                best = min(inside, key=lambda d: (not d[2], abs(d[0] - anchor.start)))
                found.setdefault(key, []).append(best[:2])
                for d in inside:
                    sharing.setdefault(d[0], set()).add(key)

    dated = Counter(place for keys in sharing.values() for place in {places[k] for k in keys})
    worded = {_article_key(url): len(text) for url, text in links}
    for key in found:
        worded[key] = max(worded[key], *(len(" ".join(n.text().split())) for n in anchors[key]))
    rank = {key: (worded[key] > LABEL_CHARS, dated[places[key]], worded[key]) for key in found}
    out: dict[str, str] = {}
    for key, bests in found.items():
        for at, iso in bests:
            if rank[key] == max(rank[k] for k in sharing[at]):
                out[wanted[key]] = iso
                break
    return out


_NO_PAGE = ("#", "mailto:", "javascript:")


def _own_date(url: str, page: str, places: set[tuple[str, str]], rostered: bool = False) -> int:
    tree = _Tree(page)
    self_key = _article_key(url).rstrip("/")
    skipped = [(n.start, n.end) for n in tree.code]
    own_parts: list[int] = []
    todo = [tree.root]
    while todo:
        node = todo.pop()
        if node.tag in ("nav", "aside", "noscript"):
            skipped.append((node.start, node.end))
            continue
        if node.tag in ("h1", "main"):
            own_parts.append(node.start)
        todo.extend(node.children())
    own_parts.sort()
    body = max(page.lower().find("<body"), 0)
    dates = [d for d in _page_dates(page)
             if d[0] >= body and not any(a <= d[0] < b for a, b in skipped)]
    if not dates and rostered:
        dates = [(m.start(), iso, False) for m in MONTH_YEAR.finditer(page) if (iso := _month_date(m))
                 and m.start() >= body and not any(a <= m.start() < b for a, b in skipped)]
    if not dates:
        return NONE
    positions = [d[0] for d in dates]
    others: list[tuple[_Node, str, str]] = []
    linked: dict[_Node, set[str]] = {}
    for anchor, href in tree.anchors:
        if href.startswith(_NO_PAGE):
            continue
        full = urllib.parse.urldefrag(urllib.parse.urljoin(url, href))[0]
        key = _article_key(full).rstrip("/")
        if key == self_key:
            continue
        others.append((anchor, key, full))
        up = anchor
        while up is not None:
            linked.setdefault(up, set()).add(key)
            up = up.parent
    taken: set[int] = set()
    for node, key, full in others:
        if _place(full) not in places and len(" ".join(node.text().split())) <= LABEL_CHARS:
            continue
        while bisect_left(own_parts, node.start) == bisect_left(own_parts, node.end):
            low, high = bisect_left(positions, node.start), bisect_left(positions, node.end)
            if high > low:
                if len({d[1][:10] for d in dates[low:high]}) <= CARD_DAYS:
                    taken.update(positions[low:high])
                break
            parent = node.parent
            if (parent is None or parent.tag in ("", "html", "body", "main", "article")
                    or any(c is not node and (c.tag, c.cls) == (node.tag, node.cls)
                           and linked.get(c, set()) - {key} for c in parent.children())):
                break
            node = parent
    return OWN if any(at not in taken for at in positions) else BORROWED


_FILE_END = re.compile(r"\.[a-z0-9]{2,5}$", re.I)


def _chosen(src: dict) -> bool:
    return bool(src.get("auto") and src.get("post_dir"))


def _names_listing(url: str) -> bool:
    last = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower()
    return last == "all" or last in NOT_POST_WORDS or bool(re.fullmatch(r"page-?\d+", last))


def _links_beneath(url: str, page: str) -> bool:
    own = urllib.parse.urlsplit(url)
    under = own.path.rstrip("/") + "/"
    links = _Links()
    links.feed(page)
    for href, _ in links.links:
        try:
            to = urllib.parse.urlsplit(urllib.parse.urljoin(url, href))
        except ValueError:
            continue
        path = to.path.rstrip("/")
        if to.netloc == own.netloc and path.startswith(under) and not _FILE_END.search(path):
            return True
    return False


# An article page states its own date in one of four places, in descending
# order of how much the publisher meant it: a standard meta tag, a <time>
# element, its own JSON payload, or the byline in the visible text.
META_DATE = re.compile(
    r"(?i)(?:article:published_time|og:published_time|datePublished|pubdate)"
    r"[^0-9]{0,40}((?:19|20)\d{2}-\d{2}-\d{2})")
TIME_TAG = re.compile(
    r'(?i)<time[^>]+datetime="((?:19|20)\d{2}-\d{2}-\d{2}[^"]{0,25})"')
# Next.js and friends ship the page's record as JSON. The page's own record
# comes first; what follows is the related-posts rail, which is why this takes
# document order rather than the closest match to the slug.
JSON_DATE = re.compile(
    r'(?i)"(?:published|published_at|publishedat|publishdate|date_published|'
    r'firstpublishedat|createdat)"\s*:\s*"((?:19|20)\d{2}-\d{2}-\d{2})')
SCRIPTS = re.compile(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>")
# A page can carry several JSON-LD nodes, and the first datePublished need not
# be the post's. Scale Labs stamps a site-level WebPage node with the time of
# the request ahead of the Article node, so every post was dated the day it
# was fetched (2026-10-06). The node typed as an article is the post.
LD_ARTICLE_DATE = re.compile(
    r'"@type"\s*:\s*"(?:Article|BlogPosting|NewsArticle|ScholarlyArticle|TechArticle|Report)"'
    r'[^<]{0,3000}?"datePublished"\s*:\s*"((?:19|20)\d{2}-\d{2}-\d{2})')
MONTH_YEAR = re.compile(
    rf"(?i)\b(?P<mon>{MON_RX})[a-z]*\.?\s+(?P<y>(?:19|20)\d{{2}})\b")
VISIBLE_HEAD = 8000
MENUS = re.compile(r"(?is)<(nav|aside)\b[^>]*>.*?</\1>")

# What the post hands to link previews. og:description is the publisher's own
# one-line account of the post, which is exactly what is missing from an index
# link, and it is present on nearly every blog platform.
DESC = re.compile(
    r'(?is)<meta[^>]+(?:property|name)="(?:og:description|twitter:description|description)"'
    r'[^>]+content="([^"]{20,600})"')
DESC_ALT = re.compile(
    r'(?is)<meta[^>]+content="([^"]{20,600})"[^>]+(?:property|name)='
    r'"(?:og:description|twitter:description|description)"')


OG_TITLE = re.compile(
    r'(?is)<meta[^>]+(?:property|name)="(?:og:title|twitter:title)"[^>]+content="([^"]{3,300})"')
TITLE_TAG = re.compile(r"(?is)<title[^>]*>(.{3,300}?)</title>")


def _own_title(page: str, site_title: str | None = None) -> str | None:
    """The post's own name, skipping anything that turns out to name the site.

    Some publishers set one og:title for every page they serve: sakana.ai
    answers "Sakana AI" for the front page and for each post alike, so three
    posts arrived under one title. That is detected by comparison, not by a
    list of site names - the home page is fetched anyway, so whatever it calls
    itself is known, and a post claiming the same name is claiming nothing.
    The <title> is right there underneath and does name the post.
    """
    for rx in (OG_TITLE, TITLE_TAG):
        for m in rx.finditer(page):
            text = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
            if not text:
                continue
            if site_title and text.casefold() == site_title.casefold():
                continue
            return text[:300]
    return None


def _summary(page: str) -> str | None:
    for rx in (DESC, DESC_ALT):
        m = rx.search(page)
        if m:
            text = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
            if text:
                return text[:1200]
    return None


def _sane(iso: str | None) -> str | None:
    """A date the page cannot have meant. Conference pages date themselves in
    the future; a parse slip dates them in the 1990s."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return None
    # A bare `YYYY-MM-DD` is what three of the four article patterns capture.
    # Comparing one of those with an aware bound raises TypeError rather than
    # returning False, so the guard used to throw on exactly the values it
    # exists to screen. Read as UTC instead.
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    return d.isoformat() if datetime(2000, 1, 1, tzinfo=timezone.utc) <= d <= now + timedelta(days=1) else None


def _visible(page: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", SCRIPTS.sub(" ", page)))


def _month_date(m: re.Match) -> str | None:
    return _sane(f"{int(m['y']):04d}-{MON3.index(m['mon'][:3].lower()) + 1:02d}-01T00:00:00+00:00")


def _byline_date(page: str, head: int = VISIBLE_HEAD) -> str | None:
    """The earliest date in the visible text, whatever its format.

    Earliest by position, not by which pattern matches first: the byline sits
    above the article, and a "September 2026" byline must beat a full date
    further down the page. Apple's research pages are exactly that shape.
    """
    # Menus first out: OpenAI's developer blog puts each post's date about
    # 12.4k characters into the visible text, behind a site menu, so the
    # window ended before it and every post went undated (2026-10-06). Only
    # <nav> and <aside> go; a <header> is often where the byline is.
    vis = _visible(MENUS.sub(" ", page))[:head]
    best: tuple[int, str] | None = None
    for rx in DATE_RXS:
        for m in rx.finditer(vis):
            iso = _sane(_date_in(m.group(0)))
            if iso and (best is None or m.start() < best[0]):
                best = (m.start(), iso)
    m = MONTH_YEAR.search(vis)
    if m and (best is None or m.start() < best[0]) and (iso := _month_date(m)):
        best = (m.start(), iso)
    return best[1] if best else None


class _PublicationMeta(HTMLParser):
    """Read explicitly labelled HTML publication metadata in any attribute order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        keys = {str(attrs.get(k) or "").casefold()
                for k in ("name", "property", "itemprop")}
        if tag == "meta" and keys & {
            "article:published_time", "datepublished", "og:published_time",
            "pubdate", "parsely-pub-date", "dc.date.issued", "publish_date",
        } and attrs.get("content"):
            self.values.append(attrs["content"])
        elif tag == "time" and "datepublished" in keys and attrs.get("datetime"):
            self.values.append(attrs["datetime"])


def _publication_date(value: str) -> str | None:
    # Retain the publisher's offset and time before falling back to a date-only
    # parse. Truncating to midnight UTC can move it to the wrong JST day.
    value = html.unescape(value).strip()
    return _sane(value) or _sane(_date_in(value))


def _first_visible_date(page: str) -> str | None:
    body = page[max(page.lower().find("<body"), 0):]
    visible = _visible(MENUS.sub(" ", body))
    found = [(m.start(), iso) for rx in DATE_RXS for m in rx.finditer(visible)
             if (iso := _sane(_date_in(m.group(0))))]
    found += [(m.start(), iso) for m in DOT_DATE.finditer(visible)
              if (iso := _sane(_date_in(f"{m['y']}-{m['m']}-{m['d']}")))]
    return min(found)[1] if found else None


def _apart(first: str, second: str) -> bool:
    return abs((datetime.fromisoformat(first).date() - datetime.fromisoformat(second).date()).days) > 1


def _dated(article: str | None, confirmed: bool, card: str | None,
           hint: str | None) -> str | None:
    if article is None:
        return hint
    if card and not confirmed and _apart(article, card):
        return card
    return article


def _article_meta(url: str, site_title: str | None = None,
                  headers: dict | None = None, byline_chars: int = VISIBLE_HEAD,
                  rendered: str | Exception | None = None,
                  facts: dict | None = None) -> tuple[str | None, str | None, str | None] | None:
    """Open the post and read what it says about itself: the date, the summary
    it hands to link previews, and its own title.

    The title matters as much as the rest. Anchor text is whatever the index
    card happened to wrap - "Learn more" on DeepMind, or a headline welded to
    the date and section name on Anthropic. The post's own og:title is the
    publisher naming the post.

    The summary is taken because the judge needs something to judge. This
    collector carries no body, and an item that is title-only scores low on
    depth and low on novelty - not because the post is shallow or stale, but
    because there is nothing in front of Jev. Measured over 1978 items,
    org_blogs came last on novelty at 0.95 with depth 0.14. The page is already being downloaded for the date, so the
    description costs nothing beyond one more pattern.

    Index pages mostly render their dates in JavaScript, so an index-only rule
    leaves almost everything undated - and an undated item is then admitted on
    the assumption that the index is reverse-chronological and still tended.
    Kimi's platform blog broke that assumption: its newest post is ten months
    old, so "near the top" meant "from last year".
    """
    try:
        if isinstance(rendered, Exception):
            raise rendered
        page = rendered if rendered is not None else get_text(url, timeout=20, headers=headers)
    except Exception:
        # Not read is not undated. Returned as None so the caller does not
        # cache it: a cached miss is never asked again, and 29 kimi.ai posts
        # and 3 openai.com posts sat undated that way (found 2026-09-29).
        return None
    page = page[:400000]
    # A feed is not a post. The RSS link sits on the index like any other link
    # and its document states a fresh date, so without this it arrives as an
    # item titled "RSS". This asks what the document is, not what it is called.
    head = page[:200].lstrip().lower()
    if head.startswith(("<?xml", "<rss", "<feed")):
        return None, None, None
    # Some frameworks ship that JSON inside a JS string, where every quote is
    # escaped. Reading both forms costs one replace and saves a second pattern.
    plain = page.replace('\\"', '"')
    metadata = _PublicationMeta()
    metadata.feed(page)
    posted = next((d for value in metadata.values if (d := _publication_date(value))), None)
    published = posted
    for rx, hay, is_metadata in (() if posted else (
            (LD_ARTICLE_DATE, plain, True), (META_DATE, page, True), (TIME_TAG, page, False),
            (JSON_DATE, page, False), (JSON_DATE, plain, False))):
        for m in rx.finditer(hay):
            iso = _publication_date(m.group(1))
            if iso:
                posted = iso
                published = iso if is_metadata else None
                break
        if posted:
            break
    if facts is not None:
        first = _first_visible_date(page) if published else None
        facts["confirmed"] = bool(first) and not _apart(published, first)
        facts["own_date"] = OWN if published else _own_date(
            url, page, facts.get("places", set()), facts.get("rostered", False))
        if facts.get("chosen"):
            facts["listing"] = not published and _links_beneath(url, page)
    return (posted or _byline_date(page, byline_chars)), _summary(page), _own_title(page, site_title)


Known = namedtuple("Known", "posted summary title rules confirmed own_date",
                   defaults=(None, None, None, RULES, False, OWN))


def _known() -> dict[str, tuple]:
    with _CACHE_LOCK, store.connect() as conn:
        return {r["url"]: Known(r["posted_at"], r["summary"], r["title"], r["rules"] or 0,
                                bool(r["confirmed"]), OWN if r["own_date"] is None else r["own_date"])
                for r in conn.execute(
                    # A row with nothing in it is a page that was never read
                    # (cached before 2026-09-29, when a failed fetch was stored
                    # as undated). It is asked again rather than trusted.
                    "SELECT url, posted_at, summary, title, rules, confirmed, own_date FROM link_dates "
                    "WHERE posted_at IS NOT NULL OR summary IS NOT NULL "
                    "OR title IS NOT NULL")}


def _write_page(conn: sqlite3.Connection, url: str, posted: str | None, summary: str | None,
                title: str | None, confirmed: bool = False, own_date: int = OWN) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute("INSERT OR REPLACE INTO link_dates "
                 "(url, posted_at, summary, title, checked_at, rules, confirmed, own_date) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (url, posted, summary, title, now, RULES, int(confirmed), own_date))


def _remember(url: str, posted: str | None, summary: str | None,
              title: str | None, confirmed: bool = False, own_date: int = OWN) -> None:
    with _CACHE_LOCK, store.connect() as conn:
        _write_page(conn, url, posted, summary, title, confirmed, own_date)


def _recall(src: dict) -> dict[str, tuple]:
    try:
        return _known()
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        _partial(src, "cache_locked")
        return {}


def _keep(src: dict, url: str, posted: str, summary: str | None, title: str | None,
          confirmed: bool = False, own_date: int = OWN) -> None:
    try:
        _remember(url, posted, summary, title, confirmed, own_date)
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        _partial(src, "cache_locked", url)


def _judged(src: dict) -> dict[str, bool]:
    try:
        with _CACHE_LOCK, store.connect() as conn:
            return {r["url"]: bool(r["listing"])
                    for r in conn.execute("SELECT url, listing FROM listing_checks")}
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        _partial(src, "cache_locked")
        return {}


def _keep_judged(src: dict, url: str, listing: bool) -> None:
    try:
        with _CACHE_LOCK, store.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO listing_checks (url, listing) VALUES (?, ?)",
                         (url, int(listing)))
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        _partial(src, "cache_locked", url)


def feeds() -> list[dict]:
    return [s for s in followed.roster()
            if s.get("enabled", 1) and s.get("url")
            and not s.get("gh_releases") and not is_github_release_url(s["url"])
            and s.get("kind") in ("org_blog", "tech_report")]


def _candidates(home: str, html: str) -> list[tuple[str, str]]:
    """Same-domain links, in the order the page lists them.

    No vocabulary decides what a post is. The only things rejected here are
    structural: another site, the index itself, a repeat, or a link with no
    text to carry a title. Whether a link is a post is settled by whether the
    page it points at states a publication date inside the window.
    """
    p = _Links()
    p.feed(html)
    links = p.links
    if p.named_by:
        ids = _Tree(html).ids
        for n, names in p.named_by:
            href = links[n][0]
            text = " ".join(ids[i].text() for i in names if i in ids)
            links[n] = (href, re.sub(r"\s+", " ", text).strip())
    home_p = urllib.parse.urlparse(home)
    out: list[tuple[str, str]] = []
    seen: dict[str, int] = {}
    for href, text in links:
        if href.startswith(("javascript:", "mailto:", "#")) or not text:
            continue
        u = urllib.parse.urlparse(urllib.parse.urljoin(home, href))
        if u.scheme not in ("http", "https") or not _same_domain(u.netloc, home_p.netloc):
            continue
        clean = urllib.parse.urlunparse((u.scheme, u.netloc, u.path, "", u.query, ""))
        filtered = u.query and u.path.strip("/") and (u.netloc, u.path) == (home_p.netloc, home_p.path)
        if clean.rstrip("/") == home.rstrip("/") or filtered or is_known_non_article(clean):
            continue
        key = _article_key(clean)
        if key in seen:
            if u.scheme == "https":
                out[seen[key]] = (clean, out[seen[key]][1])
            continue
        seen[key] = len(out)
        out.append((clean, text))
    # A link whose path is the parent of another link's path is the listing
    # those posts sit in, not a post. The index's own URL is not enough to
    # catch it when the index redirects: Sharpa's roster URL /news answers from
    # /blogs/news, which links itself as "News" above its posts, and on
    # 2026-09-30 that listing page was delivered as an item ("News - Sharpa").
    paths = [urllib.parse.urlparse(c[0]).path.rstrip("/") + "/" for c in out]
    return [c for c, pa in zip(out, paths)
            if not any(q != pa and q.startswith(pa) for q in paths)]


def post_dir_of(url: str) -> str:
    """The directory a page sits in: /blog/eleven-v4 -> /blog/."""
    return urllib.parse.urlparse(url).path.rstrip("/").rsplit("/", 1)[0] + "/"


def _partial(src: dict, reason: str, url: str | None = None) -> None:
    scan = src.get("_scan")
    if scan is None:
        return
    scan.setdefault("reason", reason)
    reasons = scan.setdefault("reasons", {})
    reasons[reason] = reasons.get(reason, 0) + 1
    if url is not None:
        # Only emit public origin/path, never a query/fragment or userinfo.
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            return
        details = scan.setdefault("details", [])
        if len(details) < _DIAGNOSTIC_LIMIT:
            details.append({"reason": reason, "url": f"{u.scheme}://{u.hostname}{u.path}"})
        else:
            scan["omitted_details"] = scan.get("omitted_details", 0) + 1


class Unreadable(Exception):
    """A blog that answered but yielded nothing this reader can use."""


def _is_feed(text: str) -> bool:
    return text[:300].lstrip().lower().startswith(("<?xml", "<rss", "<feed"))


def _feed_items(src: dict, text: str, cutoff: datetime, base: str | None = None) -> list[Item]:
    """Entries of an RSS/Atom document, dated by the feed itself.

    A feed has no `<a>` tags, so it must not go down the index path, which
    reads only those. Entry links are resolved against the feed's own URL:
    Baidu's ERNIE feed gives "/blog/posts/..." (2026-10-06), and a relative
    link stored as the item URL opens nothing.
    """
    import feedparser
    out: list[Item] = []
    parsed = feedparser.parse(text)
    if not parsed.version:
        raise Unreadable("invalid RSS/Atom")
    if parsed.bozo:
        _partial(src, "feed_parse")
    dated = [(e, urllib.parse.urljoin(base or src["url"], e.link), datetime(*st[:6], tzinfo=timezone.utc))
             for e in parsed.entries
             if (st := e.get("published_parsed") or e.get("updated_parsed")) and e.get("link")]
    src["_feed"] = {_stored_key(link): posted.isoformat() for _, link, posted in dated}
    for e, link, posted in dated:
        if posted < cutoff:
            continue
        body = html.unescape(re.sub(r"<[^>]+>", " ", e.get("summary", "")))
        out.append(Item(
            source="org_blogs", source_id=link, url=link,
            title=html.unescape(e.get("title") or "")[:300],
            author=src.get("org") or src.get("name"),
            body=re.sub(r"\s+", " ", body).strip() or None,
            lang=src.get("lang", "en"), posted_at=posted.isoformat(),
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit")
            break
    return out


# Model releases on Hugging Face, for labs whose own news pages are drawn by
# JavaScript and yield no article links (Qwen, Xiaomi MiMo, Meituan LongCat,
# ByteDance Seed): a release there is the primary item those pages announce.
# Format repackagings are the same model again, so they are left out.
HF_MODELS = ("https://huggingface.co/api/models?author={author}"
             "&sort=createdAt&direction=-1&limit=30")
HF_REPACK = re.compile(r"(?i)(gguf|fp8|fp4|int8|int4|nvfp4|awq|gptq|mlx|bnb|onnx|[48]bit|w4a16|w8a8)")
README_CHARS = 1500


def _hf_items(src: dict, cutoff: datetime) -> list[Item]:
    from .base import get_json
    h = {"User-Agent": "jev-radar/1.0"}
    out: list[Item] = []
    for m in get_json(HF_MODELS.format(author=urllib.parse.quote(src["hf_author"])), headers=h):
        mid = m.get("id") or ""
        try:
            t = datetime.fromisoformat((m.get("createdAt") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if t < cutoff:
            break  # newest first
        if HF_REPACK.search(mid.split("/")[-1]):
            continue
        try:
            readme = get_text(f"https://huggingface.co/{mid}/raw/main/README.md",
                              timeout=20, headers=h)
            # YAML front matter is tags and licence, not what the model is.
            readme = re.sub(r"(?s)\A---.*?\n---\s*", "", readme)
            body = " ".join(readme.split())[:README_CHARS] or None
        except Exception:
            body = None
        url = f"https://huggingface.co/{mid}"
        out.append(Item(
            source="org_blogs", source_id=url, url=url,
            title=f"{mid} (Hugging Face)", author=src.get("org") or src.get("name"),
            body=body, lang="en", posted_at=t.isoformat(),
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit")
            break
    return out


# Every followed organisation's GitHub accounts, `src/radar/tables/github_orgs.json`
# (2026-10-04). Some releases exist only as a repository: Anthropic's
# fermats-last-theorem and formal-math, OpenAI's NavierStokesAndEuler, none with
# a blog post. They reached the radar second-hand through Hacker News a month
# late, or not at all.
#
# 135 accounts is more than the anonymous 60-an-hour API limit, so this goes through the `gh` CLI's own login: GraphQL, 30 accounts a
# query, five queries a run. Two lists per account: newest created, and newest
# pushed.
#
# Only a repository created inside the window is news. Until 2026-10-07 an
# unseen older one was also sent, as "made public later", inferred from first
# sight against `state/github_seen.json`. But first sight records only the two
# lists of GH_LIST, so every old repository outside them looked unseen the day
# it was next pushed: of 223 GitHub items in the 72 hours to 10/7, 215 were old
# repositories (openai-python, dm_control, gemma, created 2013-2025) and 8 were
# new - about 75 a day of noise the owner could not keep up with. A repository
# really opened late is missed now; none was found among the 215. The seen
# file still keeps a repository from being sent twice.
GH_ORGS_BATCH = 30
GH_LIST = 15


def _gh_graphql(query: str) -> dict:
    import subprocess
    p = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    try:
        return (json.loads(p.stdout or "{}") or {}).get("data") or {}
    except ValueError:
        return {}


def _gh_orgs(cutoff: datetime, scan: dict | None = None, *, recover: bool = False) -> list[Item]:
    from ..paths import STATE
    roster = json.loads((CONFIG / "github_orgs.json").read_text(encoding="utf-8"))["orgs"]
    label = {gh: o["org"] for o in roster for gh in o["gh"]}
    seen_path = STATE / "github_seen.json"
    seen: dict[str, list[str]] = (json.loads(seen_path.read_text(encoding="utf-8"))
                                  if seen_path.exists() else {})
    published = set()
    if scan is not None:
        with store.connect() as conn:
            published = {r[0] for r in conn.execute(
                "SELECT url FROM items WHERE source = 'org_blogs' AND posted_at >= ?"
                " AND url LIKE 'https://github.com/%'", (cutoff.isoformat(),))}
        # An earlier runner could have advanced its file before saving. Use
        # the actual DB, not that file, to skip previous scheduled inserts.
        seen = {lg: [] for lg in label}
    fields = ("nodes { nameWithOwner url description createdAt isFork isArchived "
              "stargazerCount primaryLanguage { name } }")
    logins = list(label)
    fresh: list[tuple[str, dict]] = []
    answered = 0
    for i in range(0, len(logins), GH_ORGS_BATCH):
        chunk = logins[i:i + GH_ORGS_BATCH]
        q = "{ " + " ".join(
            f'a{j}: repositoryOwner(login: {json.dumps(lg)}) {{ '
            f'c: repositories(first: {GH_LIST}, privacy: PUBLIC, orderBy: {{field: CREATED_AT, direction: DESC}}) {{ {fields} }} '
            f'p: repositories(first: {GH_LIST}, privacy: PUBLIC, orderBy: {{field: PUSHED_AT, direction: DESC}}) {{ {fields} }} }}'
            for j, lg in enumerate(chunk)) + " }"
        data = _gh_graphql(q)
        for j, lg in enumerate(chunk):
            owner = data.get(f"a{j}")
            if not owner:
                continue
            answered += 1
            repos = {r["nameWithOwner"]: r for part in ("c", "p")
                     for r in (owner.get(part) or {}).get("nodes") or []}
            if lg not in seen:
                # First sight: only what was created inside the window is news.
                seen[lg] = sorted(repos)
                fresh.extend((lg, r) for r in repos.values()
                             if r["createdAt"] >= cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
                             and not (r.get("isFork") or r.get("isArchived")))
                continue
            known = set(seen[lg])
            for name, r in repos.items():
                if name in known and not recover:
                    continue
                known.add(name)
                if (r["createdAt"] >= cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
                        and not (r.get("isFork") or r.get("isArchived"))):
                    fresh.append((lg, r))
            seen[lg] = sorted(known)
    if scan is None:  # Legacy direct calls only; scheduled results are deduped in SQLite.
        seen_path.write_text(json.dumps(seen, indent=0), encoding="utf-8")
    out: list[Item] = []
    for lg, r in fresh:
        if r["url"] in published:
            continue
        created = datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        name = r["nameWithOwner"]
        try:
            readme = " ".join(get_text(f"https://raw.githubusercontent.com/{name}/HEAD/README.md",
                                       timeout=20, headers={"User-Agent": "jev-radar/1.0"}).split())
        except Exception:
            readme = ""
        body = " ".join(x for x in (r.get("description") or "", readme) if x)[:README_CHARS] or None
        out.append(Item(
            source="org_blogs", source_id=r["url"], url=r["url"],
            title=f"{name} (GitHub)", author=label[lg], body=body, lang="en",
            posted_at=created.isoformat(timespec="seconds"),
            metrics={"org": label[lg], "blog": f"GitHub {lg}",
                     "stars": r.get("stargazerCount"),
                     "created": r["createdAt"][:10]},
        ))
    print(f"  org_blogs/github: {answered}/{len(logins)} accounts answered, "
          f"{len(out)} new repositories")
    if scan is not None and answered < len(logins):
        scan["reason"] = "github_accounts_partial"
    return out


# Bound the scan to the existing most-recently-pushed list per account.
# Keep release checks separate from the original repo-list query so a
# failed release batch does not discard new repositories or blog items.
GH_RELEASE_BATCH = 35
GH_RELEASE_WORKERS = 4
GH_RECENT_RELEASES = 5
GH_RELEASE_FIELDS = "name tagName url publishedAt isPrerelease isDraft description"


def _gh_recent_release_batch(chunk: list[tuple[str, str]], cutoff: datetime
                             ) -> tuple[int, list[Item]]:
    queries = []
    for i, (repo, _) in enumerate(chunk):
        owner, name = repo.split("/", 1)
        queries.append(
            f'a{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ '
            f'latestRelease {{ {GH_RELEASE_FIELDS} }} '
            f'releases(first: {GH_RECENT_RELEASES}, orderBy: {{field: CREATED_AT, direction: DESC}}) '
            f'{{ nodes {{ {GH_RELEASE_FIELDS} }} }} }}'
        )
    data = _gh_graphql("{ " + " ".join(queries) + " }")
    answered, out = 0, []
    for i, (repo, org) in enumerate(chunk):
        result = data.get(f"a{i}")
        if not result or result.get("releases") is None:
            continue
        answered += 1
        recent = (result["releases"].get("nodes") or [])
        if result.get("latestRelease"):
            recent = [*recent, result["latestRelease"]]
        unique = {r["url"]: r for r in recent if r and r.get("url")}
        out.extend(_gh_release_items(repo, org, unique.values(), cutoff))
    return answered, out


def _gh_recent_releases(candidates: dict[str, str], cutoff: datetime,
                        scan: dict | None = None) -> list[Item]:
    repos = sorted(candidates.items())
    batches = [repos[i:i + GH_RELEASE_BATCH] for i in range(0, len(repos), GH_RELEASE_BATCH)]
    answered, out = 0, []
    with ThreadPoolExecutor(max_workers=GH_RELEASE_WORKERS) as pool:
        pending = [pool.submit(_gh_recent_release_batch, batch, cutoff) for batch in batches]
        for f in as_completed(pending):
            try:
                count, items = f.result()
            except Exception as exc:
                print(f"  org_blogs/github releases: batch failed ({type(exc).__name__})")
                continue
            answered += count
            out.extend(items)
    if scan is not None and answered < len(repos):
        scan.setdefault("reason", "github_releases_partial")
    print(f"  org_blogs/github releases: {answered}/{len(repos)} repositories answered, "
          f"{len(out)} stable releases in window")
    return sorted(out, key=lambda item: (item.posted_at or "", item.url), reverse=True)


# A product's own GitHub releases, stable ones only (2026-10-04). openai/codex
# published 147 releases in 9/4-10/3 and 131 of them were alphas; the owner
# wanted the 16 real ones. `releases.atom` does not say which is which, so this
# asks GraphQL, which carries `isPrerelease`.
def _gh_releases(src: dict, cutoff: datetime) -> list[Item]:
    owner, name = src["gh_releases"].split("/")
    nodes = []
    cursor = None
    for _ in range(3 if src.get("_recover") else 1):
        after = f", after: {json.dumps(cursor)}" if cursor else ""
        data = _gh_graphql(
            f'{{ repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ '
            f'releases(first: 50{after}, orderBy: {{field: CREATED_AT, direction: DESC}}) {{ '
            f'pageInfo {{ hasNextPage endCursor }} nodes {{ {GH_RELEASE_FIELDS} }} }} }} }}')
        connection = (data.get("repository") or {}).get("releases")
        if connection is None:
            raise Unreadable("GitHub releases did not answer")
        page = [r for r in connection.get("nodes") or [] if r and r.get("url")]
        nodes.extend(page)
        info = connection.get("pageInfo") or {}
        cursor = info.get("endCursor") if info.get("hasNextPage") else None
        dates = [datetime.fromisoformat(r["publishedAt"].replace("Z", "+00:00"))
                 for r in page if r.get("publishedAt")]
        if not info.get("hasNextPage") or (dates and max(dates) < cutoff):
            break
        if not cursor:
            _partial(src, "release_page_limit")
            break
    else:
        _partial(src, "release_page_limit")
    cap = src.get("_item_cap", PER_SOURCE_CAP)
    items = _gh_release_items(src["gh_releases"], src.get("org") or "",
                              {r["url"]: r for r in nodes}.values(), cutoff, cap=cap)
    if len(items) >= cap:
        _partial(src, "item_limit")
    return items


def _gh_release_items(repo: str, org: str, nodes, cutoff: datetime, *,
                      cap: int = PER_SOURCE_CAP) -> list[Item]:
    out: list[Item] = []
    for r in nodes:
        if not r or r.get("isPrerelease") or r.get("isDraft") or not r.get("publishedAt"):
            continue
        t = datetime.fromisoformat(r["publishedAt"].replace("Z", "+00:00"))
        if t < cutoff:
            continue
        out.append(Item(
            source="org_blogs", source_id=r["url"], url=r["url"],
            title=f"{repo} {r.get('name') or r['tagName']}",
            author=org,
            body=" ".join((r.get("description") or "").split())[:README_CHARS] or None,
            lang="en", posted_at=t.isoformat(),
            metrics={"org": org, "blog": f"GitHub Releases {repo}"},
        ))
        if len(out) >= cap:
            break
    return out


# How long a rendered page is given to draw its list after the document loads.
RENDER_SETTLE_MS = 3000
RENDER_IDLE_MS = 15_000
RENDER_POSTS = 16


def _render(srcs: list[dict], *, idle: bool = True) -> dict[str, str | Exception]:
    """Index pages drawn by JavaScript, loaded in a plain headless browser.

    Nothing here disguises the client: Playwright's own Chromium with its own
    "HeadlessChrome" user agent, a fresh context with no profile and no cookies,
    none of the automation-hiding flags the collection browser carries. A site
    that answers it with a refusal is recorded as unreadable and left there -
    Salesforce's research page says "Access Denied" to it (2026-09-29). One
    browser, one page at a time, outside the thread pool: the sync API is not
    shared across threads.
    """
    out: dict[str, str | Exception] = {}
    if not srcs:
        return out
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context()
            for src in srcs:
                page = ctx.new_page()
                try:
                    answer = page.goto(src["url"], wait_until="domcontentloaded", timeout=30_000)
                    # Idle is when StepFun's list is there (5 s after the
                    # document it was sometimes empty); BAAI keeps a connection
                    # open and is never idle, so the wait is capped either way.
                    try:
                        if idle:
                            page.wait_for_load_state("networkidle", timeout=RENDER_IDLE_MS)
                    except Exception:
                        pass
                    page.wait_for_timeout(RENDER_SETTLE_MS)
                    if (answer and answer.status >= 400
                            or page.title().strip().lower() in ("access denied", "403 forbidden")):
                        out[src["name"]] = Unreadable(f"refused the browser ({page.title()})")
                    else:
                        out[src["name"]] = page.content()
                except Exception as exc:
                    out[src["name"]] = exc
                finally:
                    page.close()
            browser.close()
    except Exception as exc:
        for src in srcs:
            out.setdefault(src["name"], exc)
    return out


SECTION_BODY = 1500


def _section_items(src: dict, page: str, cutoff: datetime) -> list[Item]:
    """A changelog that is one page of dated entries, each under its own heading.

    Added 2026-10-06 for Palantir's Foundry/AIP announcements: every entry is an
    `<h2>` followed by "Date published: 2026-10-01" and its text, on one page,
    and the only links on it are tag and month pages. Read as posts, the page
    yielded tag pages only, and the company was judged to publish nothing of
    its own. `sections` names the heading level; an entry is the text up to
    the next heading of that level, dated by the first date in it.
    """
    tag = src["sections"]
    home = src["url"]
    # Headings are found in the page as served; scripts are stripped from each
    # entry's text instead (`_visible`). Stripping them first cut Palantir's
    # 288k-character page to 53k and two of its five entries with it.
    body = page
    heads = list(re.finditer(rf"(?is)<{tag}\b([^>]*)>(.*?)</{tag}>", body))
    if not heads:
        raise Unreadable("no changelog headings")
    out: list[Item] = []
    for n, h in enumerate(heads):
        end = heads[n + 1].start() if n + 1 < len(heads) else len(body)
        title = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h.group(2)))).strip()
        text = html.unescape(_visible(body[h.end():end])).strip()
        if not title:
            continue
        # An entry carries an anchor to link to; a heading without one is the
        # page's own furniture (Palantir's "Announcements" over the month list).
        anchor = re.search(r'id="(?:user-content-)?([^"]+)"', h.group(1))
        if not anchor:
            continue
        url = home + "#" + anchor.group(1)
        posted = _sane(_date_in(title) or _date_in(text[:400]))
        if not posted or datetime.fromisoformat(posted) < cutoff:
            continue
        out.append(Item(
            source="org_blogs", source_id=url, url=url, title=title[:300],
            author=src.get("org") or src.get("name"),
            body=text[:SECTION_BODY] or None,
            lang=src.get("lang", "en"), posted_at=posted,
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit")
            break
    return out


# A date as changelogs write it when they leave things out: no year
# ("Sep 8"), or two digits of it ("Sep 24, 26" on Hugging Face).
LOOSE_DATE = re.compile(
    rf"(?i)\b(?P<mon>{MON_RX})[a-z]*\.?\s+(?P<d>\d{{1,2}})(?!\d)(?:,?\s+(?P<y>\d{{4}}|\d{{2}})(?!\d))?")
# "October, 2026" over a month of entries; read from headings only, where it
# is the page saying which year the entries below belong to.
YEAR_MARK = re.compile(
    rf"(?is)<h[1-6]\b[^>]*>[^<]{{0,40}}?\b(?:{MON_RX})[a-z]*,?\s+((?:19|20)\d{{2}})\b[^<]{{0,20}}</h[1-6]>")


def _loose_date(text: str, year: int) -> tuple[str, bool] | None:
    """The first date in `text`, taking `year` where none is written.
    Returns the date and whether its year was written."""
    text = text or ""
    # The earliest date, written in full or not: "Sep 8 ... until December 1,
    # 2026" is dated Sep 8, not December 1.
    fulls = [f for f in (rx.search(text) for rx in DATE_RXS) if f]
    first = min(fulls, key=lambda f: f.start()) if fulls else None
    m = LOOSE_DATE.search(text)
    if first and (not m or first.start() <= m.start()):
        full = _date_in(first.group(0))
        if full:
            return full, True
    if not m:
        return None
    y = m.group("y")
    written = y is not None
    yr = (2000 + int(y) if y and len(y) == 2 else int(y)) if y else year
    mon = MON3.index(m.group("mon")[:3].lower()) + 1
    try:
        return datetime(yr, mon, int(m.group("d")), tzinfo=timezone.utc).isoformat(), written
    except ValueError:
        return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def _block_items(src: dict, page: str, cutoff: datetime) -> list[Item]:
    """A changelog of entries that are not headed by anything `sections` can
    split on. Added 2026-10-06 for seven of them, each laid out its own way.

    `blocks` is a pattern; each match starts an entry, which runs to the next
    match. The pattern may name groups `id` (the entry's anchor), `date` and
    `title`. Further patterns, each searched inside the entry with group 1:
    `block_title`, `block_href` (the entry's own page, where it has one),
    `block_date`, `block_body`. `block_dates` is for pages that write a date
    once over several entries (xAI, Lovable): an entry takes the last one
    before it. `unescape` reads a page whose entries are JSON inside a script
    string (Scale Labs' paper list).

    Years left off are taken from the nearest "October, 2026" heading above,
    else counted back from today: walking down the page, a month later than the
    one before it means the year turned.
    """
    home = src["url"]
    body = page.replace('\\"', '"') if src.get("unescape") else page
    starts = list(re.finditer(src["blocks"], body))
    if not starts:
        raise Unreadable("no matching changelog entries")
    labels = ([(m.start(), m.group(1)) for m in re.finditer(src["block_dates"], body)]
              if src.get("block_dates") else [])
    marks = [(m.start(), int(m.group(1))) for m in YEAR_MARK.finditer(body)]
    now = datetime.now(timezone.utc)
    year, last_month, last_mark = now.year, None, None

    def grab(key: str, blk: str, m: re.Match) -> str | None:
        if key in m.re.groupindex and m.group(key):
            return m.group(key)
        if src.get("block_" + key):
            g = re.search(src["block_" + key], blk)
            return g.group(1) if g else None
        return None

    out: list[Item] = []
    seen: set[str] = set()
    for n, m in enumerate(starts):
        end = starts[n + 1].start() if n + 1 < len(starts) else len(body)
        blk = body[m.start():end]
        # A pattern may start inside a tag (Cerebras: the container's class);
        # the rest of that tag is not text.
        lead = re.match(r"[^<]*?>", blk)
        text = html.unescape(_visible(blk[lead.end():] if lead else blk)).strip(" ​")
        raw_date = grab("date", blk, m)
        if raw_date is not None:
            raw_date = html.unescape(_visible(raw_date))
        if raw_date is None and labels:
            before = [t for at, t in labels if at <= m.start() + len(m.group(0))]
            raw_date = before[-1] if before else None
        mark = [y for at, y in marks if at < m.start()]
        if mark and mark[-1] != last_mark:
            year, last_month, last_mark = mark[-1], None, mark[-1]
        where = raw_date if raw_date is not None else text[:400]
        where = re.sub(r"(\d)(?:st|nd|rd|th)(?=,?\s)", r"\1", where, flags=re.I)
        # An anchor as the date ("oct-5-2026" on Lovable) reads once its
        # hyphens are spaces; an ISO one is read before that is tried.
        got = _loose_date(where, year) or _loose_date(where.replace("-", " "), year)
        if not got:
            continue
        posted, written = got
        d = datetime.fromisoformat(posted)
        if not written:
            if last_month is not None and d.month > last_month:
                year -= 1
                d = d.replace(year=year)
            if d > now + timedelta(days=1):
                year -= 1
                d = d.replace(year=year)
            posted = d.isoformat()
        last_month = d.month
        year = d.year
        posted = _sane(posted)
        if not posted or datetime.fromisoformat(posted) < cutoff:
            continue
        title = grab("title", blk, m)
        title = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", title or ""))).strip(" \u200b")
        body_text = grab("body", blk, m)
        body_text = (html.unescape(_visible(body_text)).strip(" ​") if body_text is not None
                     else text)
        if not title:
            # Entries with no title of their own (OpenAI's API changelog)
            # are named by their opening words.
            title = body_text[:150]
        if not title:
            continue
        href = grab("href", blk, m)
        if href:
            url = urllib.parse.urljoin(home, html.unescape(href))
        else:
            anchor = grab("id", blk, m) or f"{posted[:10]}-{_slug(title)}"
            url = home + "#" + anchor
        if url in seen:
            continue
        seen.add(url)
        out.append(Item(
            source="org_blogs", source_id=url, url=url, title=title[:300],
            author=src.get("org") or src.get("name"),
            body=body_text[:SECTION_BODY] or None,
            lang=src.get("lang", "en"), posted_at=posted,
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit")
            break
    return out


def _is_excluded(src: dict, url: str) -> bool:
    path = urllib.parse.urlsplit(url).path
    return any(path.startswith(entry) if entry.endswith("/")
               else path.rstrip("/") == entry for entry in src.get("not_posts", ()))


def _undated(src: dict, url: str) -> None:
    src.setdefault("_undated", set()).add(url)
    if url not in src.get("_named_undated", ()):
        _partial(src, "undated_article", url)


def _stored_key(url: str) -> str:
    return _article_key(url).rstrip("/")


def _not_listed_by_roster(src: dict, url: str) -> bool:
    if _is_excluded(src, url) or is_known_non_article(url):
        return True
    if _chosen(src) and _names_listing(url):
        return True
    prefix = src.get("post_prefix")
    if prefix and not urllib.parse.urlparse(url).path.startswith(
            (prefix,) if isinstance(prefix, str) else tuple(prefix)):
        return True
    dirs = src.get("post_dir")
    return bool(dirs) and post_dir_of(url) not in ((dirs,) if isinstance(dirs, str) else dirs)


def _path_date(url: str) -> str | None:
    path = urllib.parse.urlparse(url).path
    compact = COMPACT_DATE.search(path)
    return _sane(_date_in(path) or (_date_in("-".join(compact.groups())) if compact else None))


def _no_post(src: dict, url: str) -> None:
    src.setdefault("_no_post", set()).add(url)


def _script_items(src: dict, page: str, cutoff: datetime) -> list[Item]:
    found = re.search(rf"""(?is)<script\b[^>]*\bid=["']{re.escape(src["script_posts"])}["'][^>]*>(.*?)</script>""",
                      page)
    try:
        entries = json.loads(found.group(1)) if found else None
    except ValueError:
        entries = None
    if not isinstance(entries, list):
        raise Unreadable("no list of posts in the page")
    dated: list[tuple[datetime, str, dict]] = []
    for entry in entries:
        if not (isinstance(entry, dict) and isinstance(entry.get("href"), str)
                and isinstance(entry.get("title"), str)):
            continue
        posted = _publication_date(str(entry.get("date") or ""))
        url = urllib.parse.urljoin(src["url"], entry["href"])
        if not posted or _is_excluded(src, url):
            continue
        when = datetime.fromisoformat(posted)
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        if when >= cutoff:
            dated.append((when, url, entry))
    out: list[Item] = []
    for when, url, entry in sorted(dated, key=lambda d: d[0], reverse=True):
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit")
            break
        out.append(Item(
            source="org_blogs", source_id=url, url=url, title=entry["title"][:300],
            author=src.get("org") or src.get("name"),
            body=str(entry.get("summary") or "") or None,
            lang=src.get("lang", "en"), posted_at=when.isoformat(),
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
    return out


SITEMAP_ENTRY = re.compile(r"(?s)<url>(.*?)</url>")
OWN_PUBLISHED = re.compile(r'"datePublished"\s*:\s*"([^"]{10,40})"')


def _sitemap_items(src: dict, text: str, cutoff: datetime,
                   headers: dict | None) -> list[Item]:
    prefix = src["post_prefix"]
    listed: dict[str, datetime] = {}
    for entry in SITEMAP_ENTRY.findall(text):
        loc = re.search(r"<loc>\s*([^<]+?)\s*</loc>", entry)
        if not loc:
            continue
        url = html.unescape(loc.group(1))
        if not urllib.parse.urlsplit(url).path.startswith(prefix) or _is_excluded(src, url):
            continue
        mod = re.search(r"<lastmod>\s*([^<]+?)\s*</lastmod>", entry)
        try:
            when = datetime.fromisoformat(mod.group(1).replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            continue
        listed[url] = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    if not listed:
        raise Unreadable("no posts in the site map")
    parents = {u.rstrip("/").rsplit("/", 1)[0] for u in listed}
    changed = sorted((u for u, when in listed.items()
                      if when >= cutoff and u.rstrip("/") not in parents),
                     key=listed.get, reverse=True)
    src.setdefault("_held", set()).update(listed)
    known = _recall(src)
    out: list[Item] = []
    probes = 0
    for url in changed:
        entry = Known(*known.get(url, ()))
        posted, summary, title = _sane(entry.posted), entry.summary, entry.title
        again = bool(posted) and entry.rules != RULES and src.get("_turn", False)
        if not posted or again:
            if not again:
                if probes >= src.get("_probe_cap", MAX_PROBES):
                    _partial(src, "probe_limit", url)
                    continue
                probes += 1
            try:
                page = get_text(url, timeout=20, headers=headers)[:400000]
            except Exception:
                if not again:
                    _partial(src, "article_fetch", url)
                    continue
            else:
                stated = OWN_PUBLISHED.search(page)
                found = _publication_date(stated.group(1)) if stated else None
                if not found and not again:
                    _undated(src, url)
                    continue
                posted = found or posted
                summary = _summary(page) or summary
                title = _own_title(page) or title
                if again:
                    src.setdefault("_fixes", []).append((url, posted, summary, title, True, OWN))
                else:
                    _keep(src, url, posted, summary, title)
        if datetime.fromisoformat(posted) < cutoff:
            continue
        out.append(Item(
            source="org_blogs", source_id=url, url=url,
            title=(title or url.rstrip("/").rsplit("/", 1)[-1])[:300],
            author=src.get("org") or src.get("name"), body=summary,
            lang=src.get("lang", "en"), posted_at=posted,
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
    out.sort(key=lambda item: datetime.fromisoformat(item.posted_at), reverse=True)
    cap = src.get("_item_cap", PER_SOURCE_CAP)
    if len(out) > cap:
        _partial(src, "item_limit")
    return out[:cap]


def _one(src: dict, cutoff: datetime, rendered: str | Exception | None = None) -> list[Item]:
    if src.get("hf_author"):
        return _hf_items(src, cutoff)
    if src.get("gh_releases") or is_github_release_url(src["url"]):
        return []
    if isinstance(rendered, Exception):
        raise rendered
    home = src["url"]
    # `extra_urls` holds a blog's feed where one exists. It was written into the
    # roster and never read until 2026-09-29. A feed carries its own dates and
    # summaries, so when either URL is one, it is read in place of the index.
    # `honest_ua` names this client plainly instead of the browser string the
    # shared fetcher sends. ai.meta.com answers 400 to the latter and 200 to
    # "jev-radar/1.0" (2026-09-29): identifying truthfully, not evading.
    headers = {"User-Agent": "jev-radar/1.0"} if src.get("honest_ua") else None
    if src.get("sitemap"):
        return _sitemap_items(src, get_text(src["sitemap"], timeout=20, headers=headers,
                                            accept="application/xml"), cutoff, headers)
    html_text, home_error = rendered, None
    for url in (() if rendered is not None else (home, *(src.get("extra_urls") or []))):
        try:
            text = get_text(url, timeout=20, headers=headers)
        except Exception as exc:
            # The index may refuse while the feed answers (Medium: 403 on the
            # page, 200 on /feed), so a failed index does not end the blog.
            if url == home:
                home_error = exc
            continue
        if _is_feed(text):
            return _feed_items(src, text, cutoff, base=url)
        if url == home:
            html_text = text
    if html_text is None:
        raise home_error or Unreadable("no URL answered")
    if src.get("script_posts"):
        return _script_items(src, html_text, cutoff)
    if src.get("sections"):
        return _section_items(src, html_text, cutoff)
    if src.get("blocks"):
        return _block_items(src, html_text, cutoff)
    candidates = _candidates(home, html_text)
    # Fewer than this many same-domain links means the index is drawn by
    # JavaScript (or is not an index), and the run would otherwise report the
    # blog as reachable while it yields nothing - 14 blogs sat like that,
    # Qwen, ByteDance Seed and Tencent Hunyuan among them.
    sparse_index = src.get("sparse_index", False)
    if len(candidates) < (1 if sparse_index else MIN_LINKS):
        raise Unreadable(f"{len(candidates)} links on the index (JavaScript-drawn?)")
    # `post_prefix`: where a blog's posts live, for an index whose page also
    # links every other section of the site (SoftBank's press list links News,
    # Notices, IR, Sustainability beside the releases).
    # One prefix or a list of them.
    # `post_dir`: posts are the direct children of this directory, and nothing
    # deeper. A prefix cannot say that: ElevenLabs' posts are /blog/<slug>
    # while /blog/category/<name> are listings, and on 2026-09-30 six of its
    # eight items were those listings. `radar discover` writes this key for the
    # indexes it adds (see discover._post_dir).
    candidates = [c for c in candidates if not _not_listed_by_roster(src, c[0])]
    # Sparse homepages can show event dates beside announcement links.
    # Require the linked article's own date instead of borrowing from the index.
    dates = ({} if sparse_index or src.get("article_date_only")
             else _card_dates(home, html_text, candidates))
    site_title = _own_title(html_text)
    known = _recall(src)

    if not candidates:
        raise Unreadable("no matching article links")
    rostered = bool(src.get("post_dir") or src.get("post_prefix"))
    chosen = _chosen(src)
    judged = _judged(src) if chosen else {}
    turn = src.get("_turn", False)
    path_dated = {url: _path_date(url) for url, _ in candidates}
    listed = {url for url, _ in candidates if path_dated[url] or _sane(dates.get(url))}
    dated_places = {_place(url) for url in listed} if dates else set()
    src["_index"] = {"links": {url for url, _ in candidates}, "rostered": rostered,
                     "cards": {_stored_key(url): card for url, day in dates.items() if (card := _sane(day))},
                     "places": dated_places, "site_title": site_title, "headers": headers}

    def no_place(url: str) -> bool:
        return bool(dates) and not rostered and url not in listed and _place(url) not in dated_places

    def lists_others(url: str, own: int) -> bool:
        return own != OWN and url not in listed and (rostered or _place(url) in dated_places)

    def stale(url: str) -> bool:
        return url in known and Known(*known[url]).rules != RULES

    drawn: dict[str, str | Exception] = {}
    if src.get("render_posts"):
        unread = [url for url, _ in candidates if not no_place(url)
                  and (not _sane(Known(*known.get(url, ())).posted) or (turn and stale(url)))]
        drawn = _render([{"name": url, "url": url} for url in unread[:RENDER_POSTS]],
                        idle=False)
    out: list[Item] = []
    probes = 0
    dated = 0
    full = False
    places: set[tuple[str, str]] = set()
    unopened: list[tuple[str, str]] = []

    def not_opened(reason: str, url: str) -> None:
        if rostered:
            _partial(src, reason, url)
        else:
            unopened.append((reason, url))

    for clean, text in candidates:
        if no_place(clean):
            if stale(clean):
                _no_post(src, clean)
            continue
        card = _sane(dates.get(clean))
        hint = _sane(_date_in(urllib.parse.urlparse(clean).path)) or card or path_dated[clean]
        entry = Known(*known.get(clean, ()))
        cached = _sane(entry.posted)
        summary, own_title = entry.summary, entry.title
        current = entry.rules == RULES
        again = bool(cached) and not current and turn
        if judged.get(clean):
            _no_post(src, clean)
            continue
        ask = chosen and clean not in judged
        own = entry.own_date if current else OWN
        posted = (_dated(cached, entry.confirmed, card, hint) if cached and current
                  else cached or hint)
        if current and cached and posted != cached:
            src.setdefault("_fixes", []).append((clean, posted, summary, own_title, True, own))
        if full and not again:
            if posted and lists_others(clean, own):
                _no_post(src, clean)
                continue
            src.setdefault("_held", set()).add(clean)
            if posted:
                places.add(_place(clean))
            continue
        opened = False
        if again and src.get("render_posts") and clean not in drawn:
            pass
        elif again or ((not cached or ask) and probes < src.get("_probe_cap", MAX_PROBES)):
            if not again:
                probes += 1
            facts = {"places": dated_places, "rostered": rostered, "chosen": chosen}
            meta = _article_meta(clean, site_title, headers,
                                 src.get("byline_chars", VISIBLE_HEAD), drawn.get(clean), facts)
            if meta is not None and "listing" in facts:
                _keep_judged(src, clean, facts["listing"])
                if facts["listing"]:
                    _no_post(src, clean)
                    if not again:
                        probes -= 1
                    continue
            if meta is not None and (again or not cached):
                opened = True
                probed, desc, name = meta
                confirmed, own = facts.get("confirmed", False), facts.get("own_date", OWN)
                posted = _dated(probed, confirmed, card, hint) or cached
                summary = desc or summary
                own_title = name or own_title
                # Cache only a dated, successfully read article. An undated row
                # should be eligible for a future probe, even with a title.
                settled = confirmed or bool(card)
                if again or (posted and clean in src.get("_items", ())):
                    src.setdefault("_fixes", []).append(
                        (clean, posted, summary, own_title, settled, own))
                elif posted:
                    _keep(src, clean, posted, summary, own_title, settled, own)
            elif meta is None and not posted:
                not_opened("article_fetch", clean)
        elif posted is None or ask:
            not_opened("probe_limit", clean)
            src.setdefault("_held", set()).add(clean)
            # Keep scanning: later links may carry explicit index dates.
            continue
        if posted and lists_others(clean, own):
            _no_post(src, clean)
            if own == NONE and (src.get("article_date_only") or rostered):
                _undated(src, clean)
            continue
        src.setdefault("_held", set()).add(clean)
        if posted and card:
            src.setdefault("_carded", {})[clean] = posted
        if posted:
            dated += 1
            places.add(_place(clean))
        elif src.get("article_date_only") or rostered:
            if opened:
                _undated(src, clean)
            else:
                _partial(src, "undated_article", clean)
        if not posted or datetime.fromisoformat(posted) < cutoff or full:
            continue
        if len(out) >= src.get("_item_cap", PER_SOURCE_CAP):
            _partial(src, "item_limit", clean)
            full = True
            continue
        out.append(Item(
            source="org_blogs",
            source_id=clean,
            url=clean,
            title=(own_title or text)[:300],
            author=src.get("org") or src.get("name"),
            body=summary,
            lang=src.get("lang", "en"),
            posted_at=posted,
            metrics={"org": src.get("org") or "", "blog": src.get("name") or ""},
        ))
    for reason, url in unopened:
        if _place(url) in places:
            _partial(src, reason, url)
    if not dated:
        raise Unreadable("no reliable article dates")
    return out


def _judge_listings(src: dict) -> None:
    judged = _judged(src)
    headers = {"User-Agent": "jev-radar/1.0"} if src.get("honest_ua") else None
    probes = 0
    for url, *_ in src.get("_stored", ()):
        listing = judged.get(url)
        if listing is None and probes < src.get("_probe_cap", MAX_PROBES) \
                and not _not_listed_by_roster(src, url):
            probes += 1
            facts = {"chosen": True}
            if _article_meta(url, headers=headers, facts=facts) is not None and "listing" in facts:
                listing = facts["listing"]
                _keep_judged(src, url, listing)
        if listing:
            _no_post(src, url)


def _judge_stored(src: dict) -> None:
    if _chosen(src):
        _judge_listings(src)
    index, feed = src.get("_index"), src.get("_feed")

    def borrowed(url: str, own: int | None) -> bool:
        return own == BORROWED and bool(index["rostered"] or index["places"]) and not _path_date(url)

    ask: list[tuple[str, str, int | None]] = []
    for url, posted_at, rules, own in src.get("_stored", ()):
        if _not_listed_by_roster(src, url):
            _no_post(src, url)
        elif rules == RULES:
            if index and url not in index["links"] and borrowed(url, own):
                _no_post(src, url)
        elif not src.get("_turn"):
            continue
        elif feed is not None:
            if rules is None:
                continue
            listed = feed.get(_stored_key(url))
            if listed:
                src.setdefault("_fixes", []).append((url, listed, None, None, True, OWN))
            elif posted_at and posted_at >= min(feed.values(), default="9999"):
                _no_post(src, url)
        elif index and url not in index["links"]:
            ask.append((url, posted_at, rules))
    if not ask:
        return
    drawn = (_render([{"name": url, "url": url} for url, *_ in ask[:RENDER_POSTS]], idle=False)
             if src.get("render_posts") else {})
    for url, posted_at, rules in ask:
        if src.get("render_posts") and url not in drawn:
            continue
        facts = {"places": index["places"], "rostered": index["rostered"]}
        meta = _article_meta(url, index["site_title"], index["headers"],
                             src.get("byline_chars", VISIBLE_HEAD), drawn.get(url), facts)
        if meta is None:
            continue
        probed, desc, name = meta
        confirmed, own = facts.get("confirmed", False), facts.get("own_date", OWN)
        if borrowed(url, own):
            _no_post(src, url)
        card = index["cards"].get(_stored_key(url)) or (posted_at if rules is None else None)
        day = _dated(probed, confirmed, card, _path_date(url) or card)
        src.setdefault("_fixes", []).append((url, day, desc, name, confirmed or bool(card), own))


def _read(src: dict, cutoff: datetime, rendered: str | Exception | None) -> list[Item]:
    try:
        return _one(src, cutoff, rendered)
    finally:
        _judge_stored(src)


def _stored_items(now: datetime) -> dict[str, list[tuple[str, str, int | None, int | None]]]:
    out: dict[str, list[tuple[str, str, int | None, int | None]]] = {}
    with _CACHE_LOCK, store.connect() as conn:
        for r in conn.execute(
                "SELECT i.url, i.posted_at, i.metrics, d.url AS read, d.rules, d.own_date FROM items i "
                "LEFT JOIN link_dates d ON d.url = i.url "
                "WHERE i.source = 'org_blogs' AND i.fetched_at >= ?",
                ((now - timedelta(days=SITE_DAYS)).isoformat(),)):
            metrics = json.loads(r["metrics"] or "{}") or {}
            if metrics.get(NO_POST) or not metrics.get("blog"):
                continue
            out.setdefault(metrics["blog"], []).append(
                (r["url"], r["posted_at"], None if r["read"] is None else r["rules"] or 0,
                 r["own_date"]))
    return out


def _correct(fixes: list[tuple], no_posts: set[tuple[str, str]], held: set[str]) -> None:
    if not fixes and not no_posts:
        return
    with _CACHE_LOCK, store.connect() as conn:
        for url, posted, summary, title, confirmed, own_date in sorted(fixes, key=lambda f: f[4]):
            row = conn.execute("SELECT summary, title FROM link_dates WHERE url = ?", (url,)).fetchone()
            _write_page(conn, url, posted, summary or (row and row["summary"]),
                        title or (row and row["title"]), confirmed, own_date)
            if posted:
                conn.execute("UPDATE items SET posted_at = ? WHERE source = 'org_blogs' AND url = ?",
                             (store.iso_or_none(posted), url))
        for blog, url in no_posts:
            if _stored_key(url) in held:
                continue
            for r in conn.execute("SELECT id, metrics FROM items WHERE source = 'org_blogs' AND url = ?",
                                  (url,)).fetchall():
                metrics = json.loads(r["metrics"] or "{}") or {}
                if metrics.get("blog") == blog:
                    conn.execute("UPDATE items SET metrics = ? WHERE id = ?",
                                 (json.dumps({**metrics, NO_POST: 1}, ensure_ascii=False), r["id"]))


def _mark_ai_only() -> None:
    names = sorted({e["name"] for e in followed.roster() if e.get("ai_only") and e.get("name")})
    if not names:
        return
    with _CACHE_LOCK, store.connect() as conn:
        conn.execute(
            f"""UPDATE items SET metrics = json_set(metrics, '$.ai_only', 1)
                 WHERE source = 'org_blogs'
                   AND json_extract(metrics, '$.blog') IN ({",".join("?" * len(names))})
                   AND COALESCE(json_extract(metrics, '$.ai_only'), 0) = 0""", names)


def _verified_backfill(now: datetime) -> list[Item]:
    """Dated public links verified in the December coverage audit.

    Keep the original date and URL. These are a bounded recovery batch for
    the archive, not synthetic new releases or an alternative crawler.
    """
    records = json.loads((CONFIG / "org_news_backfill.json").read_text(encoding="utf-8"))
    cutoff = now - timedelta(days=30)
    out = []
    for r in records:
        url = r["url"]
        if is_github_release_url(url):
            continue
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("backfill requires a public HTTPS URL")
        published = datetime.fromisoformat(r["posted_at"].replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        if cutoff <= published <= now:
            out.append(Item(source="org_blogs", source_id=url, url=url, title=r["title"],
                            author=r["org"], lang=r.get("lang", "en"), posted_at=published.isoformat(),
                            metrics={"org": r["org"], "blog": "Verified backfill"}))
    return out


def _run_summary(now: datetime, updates: dict, names: dict[str, str],
                 undated: dict[str, int]) -> None:
    lines = [f"org_blogs/undated {name}: {count} posts state no date"
             for name, count in sorted(undated.items())]
    for key, row in sorted(updates.items()):
        since = row.get("unread_since")
        if since and now - datetime.fromisoformat(since) >= UNREAD_AFTER:
            lines.append(f"org_blogs/unread {key} ({names.get(key, key)}): not read to the end "
                         f"since {since[:10]}: {row['reason'] or row['status']}")
    for line in lines:
        print(f"  {line}")
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path and lines:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("### Official sources\n" + "".join(f"- {line}\n" for line in lines))


def fetch_org_blogs(days: int = 4, *, source_coverage: dict | None = None) -> list[Item]:
    srcs = feeds()
    now = datetime.now(timezone.utc)
    with store.connect() as conn:
        prior = coverage.load(conn)
    updates = source_coverage if source_coverage is not None else {}
    items: list[Item] = []
    failed: list[str] = []
    article_gaps: dict[str, dict] = {}
    stored = _stored_items(now)
    pending = sorted(raw["source_id"] for raw in srcs
                     if raw["source_id"] in prior and prior[raw["source_id"]].get("rules") != RULES)
    due = set(pending[:math.ceil(len(srcs) / LOOK_BACK_RUNS)])
    waiting = set(pending) - due
    on_site = {url for rows in stored.values() for url, *_ in rows}

    def tracked(raw: dict):
        key = raw["source_id"]
        identity = coverage.identity(raw)
        old = prior.get(key, {})
        start, recover = coverage.window(now, raw.get("lookback_days", days), old, identity)
        if key in due:
            start, recover = now - timedelta(days=SITE_DAYS), True
        src = {**raw, "_scan": {}, "_recover": recover, "_undated": set(),
               "_named_undated": set(old.get("undated", ())
                                     if old.get("identity") == identity else ()),
               "_turn": key not in waiting, "_stored": stored.get(raw["name"], []),
               "_items": on_site}
        if recover:
            src.update(_item_cap=60, _probe_cap=100)
        return key, identity, old, start, src

    undated_counts: dict[str, int] = {}

    fixes: list[tuple] = []
    no_posts: set[tuple[str, str]] = set()
    held: set[str] = set()
    carded: dict[str, str] = {}

    def settle(key: str, src: dict, start: datetime) -> None:
        keep_undated(key, src)
        if src["_turn"]:
            updates[key]["rules"] = RULES
        if key in due and updates[key]["pending_from"]:
            updates[key]["pending_from"] = start.isoformat()
        fixes.extend(src.get("_fixes", ()))
        no_posts.update((src["name"], url) for url in src.get("_no_post", ()))
        held.update(_stored_key(url) for url in src.get("_held", ()))
        held.update(src.get("_feed", ()))
        carded.update(src.get("_carded", {}))

    def keep_undated(key: str, src: dict) -> None:
        named = [*sorted(src["_named_undated"] - src["_undated"]), *sorted(src["_undated"])]
        if named:
            updates[key]["undated"] = named[-NAMED_UNDATED_CAP:]
        if src["_undated"]:
            undated_counts[f"{key} ({src['name']})"] = len(src["_undated"])

    rendered = _render([s for s in srcs if s.get("render")])
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = {}
        for raw in srcs:
            key, identity, old, start, src = tracked(raw)
            futs[pool.submit(_read, src, start, rendered.get(src["name"]))] = (
                key, identity, old, start, src)
        for f in as_completed(futs):
            key, identity, old, start, src = futs[f]
            try:
                got = f.result()
            except Exception as exc:
                if src["_scan"]:
                    article_gaps[key] = src["_scan"]
                reason = str(getattr(exc, "code", type(exc).__name__))
                updates[key] = coverage.result(now, start, identity, old, "error", reason=reason)
                settle(key, src, start)
                failed.append(f"{src['name']}: {str(exc)[:70]}")
                continue
            if src["_scan"]:
                article_gaps[key] = src["_scan"]
            reason = src["_scan"].get("reason", "")
            status = "partial" if reason else ("items" if got else "empty")
            updates[key] = coverage.result(now, start, identity, old, status, len(got), reason)
            settle(key, src, start)
            if src.get("ai_only"):
                for it in got:
                    it.metrics = {**(it.metrics or {}), "ai_only": 1}
            items.extend(got)

    key = coverage.GITHUB_GROUP
    # Treat a changed account roster as a new observation, not a retroactive
    # success under a previous set of accounts.
    roster = json.loads((CONFIG / "github_orgs.json").read_text(encoding="utf-8"))
    identity = coverage.identity({"url": json.dumps(roster["orgs"], sort_keys=True)})
    old = prior.get(key, {})
    start, recover = coverage.window(now, days, old, identity)
    scan: dict = {}
    try:
        got = _gh_orgs(start, scan, recover=recover)
        reason = scan.get("reason", "")
        updates[key] = coverage.result(now, start, identity, old,
                                       "partial" if reason else ("items" if got else "empty"),
                                       len(got), reason)
        items.extend(got)
    except Exception as exc:
        updates[key] = coverage.result(now, start, identity, old, "error",
                                       reason=type(exc).__name__)
        failed.append(f"github_orgs: {str(exc)[:70]}")

    for item in items:
        item.posted_at = carded.get(item.url, item.posted_at)
    automatic = {item.url for item in items}
    recovered = [item for item in _verified_backfill(now) if item.url not in automatic]
    items.extend(recovered)
    active = {raw["source_id"] for raw in srcs}
    for entry in followed.roster():
        if entry.get("source_id") not in active:
            no_posts.update((entry["name"], url) for url, *_ in stored.get(entry.get("name"), ())
                            if _not_listed_by_roster(entry, url))
    _correct(fixes, no_posts, held | {_stored_key(item.url) for item in items})
    _mark_ai_only()
    logs = {key: {"status": row["status"], "count": row["count"], "reason": row["reason"]}
            for key, row in updates.items()}
    print(f"  org_blogs/coverage: {json.dumps(logs, sort_keys=True)}")
    for key, gap in sorted(article_gaps.items()):
        print(f"  org_blogs/gap {key}: {json.dumps(gap, sort_keys=True)}")
    print(f"  org_blogs/backfill: {len(recovered)} verified links not in this automatic batch")
    print(f"  org_blogs: {sum(r['status'] in ('items', 'empty') for r in updates.values())}"
          f"/{len(updates)} sources completed, {len(items)} items")
    for line in sorted(failed):
        print(f"    unreadable - {line}")
    names = {raw["source_id"]: raw["name"] for raw in srcs}
    names[coverage.GITHUB_GROUP] = "GitHub accounts"
    _run_summary(now, updates, names, undated_counts)
    return items


ORG_BLOG_SOURCES = [
    Source("org_blogs", fetch_org_blogs, cadence="slow",
           note=f"{len(feeds())} 本の公式ブログ・テックレポート（見出しのみ）"),
]
