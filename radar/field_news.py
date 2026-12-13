"""The field-news page: the headphones and earphones of major makers, read from their own sites.

``python -m radar.cli field-news --out DIR [--now ISO]`` reads every configured
maker's listing, reads the product pages that are due and writes
``DIR/index.html`` from every product read so far.

``config/field_news.json`` holds one entry per maker under ``makers``:

- ``name``: the maker's name, as the page shows it.
- ``sitemap``: the listing. When it is a sitemap index, the sitemaps in it whose
  address matches ``sitemaps`` are read.
- ``pages``: which addresses of the listing are product pages. In ``sitemaps``
  and ``pages`` a ``*`` stands for one or more characters other than ``/``.
- ``read``: how a product page is read.
  - ``page``: its own HTML. Name, picture, price and currency come from its
    JSON-LD Product, and the kind text from the product type of its product
    data (``var meta``).
  - ``html``: its own HTML. The elements named under ``fields`` give the name
    (the element's own text), the kind text, the price (the first of a list
    of elements that gives an amount; none gives オープン価格), 生産完了 and
    発売日, and ``og:image`` the picture.
  - ``browser``: as ``html``, but read from the page as a headless Chromium
    shows it once its script has filled in the price. The browser reaches no
    host but the maker's, loads no picture, font or media, and keeps its cache
    from page to page.
- ``kinds``: patterns over the kind text, in order, to wired, wireless or
  headphones. A product whose kind text matches none is not shown.
- ``skip`` (optional): a pattern over the name; a product it matches is not
  shown.

What the runs read accumulates in radar's database (tables
``field_news_makers`` and ``field_news_products``). A listing is read on every
run. A product page is read when its address first appears in the listing, then
again once its last reading is 7 days old; at most 150 a run, the rest waiting
for later runs. Requests go one at a time, at least 3 seconds apart; the
requests a page shown in the browser makes for its own parts may be open
together. A maker that refuses (HTTP 403, 429, 503) or fails is not asked again
in the run and is named in the summary; its products already read stay.
"""
from __future__ import annotations

import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from . import store
from .paths import CONFIG

TEMPLATE = Path(__file__).with_name("field_news.html")
USER_AGENT = "Mozilla/5.0 (compatible; field-news maker reader)"
RATES = "https://api.frankfurter.dev/v2/providers/ecb/rates?base={}&quotes=JPY"
JST = timezone(timedelta(hours=9))
PAUSE_S = 3.0           # between one request and the next
REREAD = timedelta(days=7)
CAP = 150               # product pages a run
EARLIER = "これまでの製品"
SIGNS = {"JPY": "¥", "USD": "$"}  # any other currency shows its code
# What the browser does not load: pictures, fonts and media.
BLOCKED = [f"*.{ext}*" for ext in ("jpg", "jpeg", "png", "webp", "gif", "avif", "svg", "ico", "woff", "woff2",
                                   "ttf", "otf", "eot", "mp4", "webm", "mov", "m4v", "m3u8", "mp3", "m4a", "ogg", "wav")]


class Refused(Exception):
    """A maker's answer that ends its reading for the run."""


# --- reading HTML ---------------------------------------------------------

class Node:
    def __init__(self, tag: str, attrs: dict, parent: "Node | None"):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    def text(self, own: bool = False) -> str:
        if self.tag in ("script", "style"):
            return ""
        parts = [c if isinstance(c, str) else ("" if own else c.text()) for c in self.children]
        return " ".join(" ".join(parts).split())

    def walk(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.walk()


class Tree(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("#root", {}, None)
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: v or "" for k, v in attrs}, self.at)
        self.at.children.append(node)
        if tag not in self.VOID:
            self.at = node

    def handle_endtag(self, tag):
        node = self.at
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.at = node.parent

    def handle_data(self, data):
        self.at.children.append(data)


def _compound(part: str):
    tag = re.match(r"[\w-]*", part).group(0)
    return tag, re.findall(r"\.([\w-]+)", part), re.findall(r"#([\w-]+)", part)


def _matches(node: Node, compound) -> bool:
    tag, classes, ids = compound
    have = node.attrs.get("class", "").split()
    return ((not tag or node.tag == tag) and all(c in have for c in classes)
            and all(node.attrs.get("id") == i for i in ids))


def select(tree: Tree, selector: str) -> list[Node]:
    """The elements a selector of tags, classes and ids, joined by spaces or ``>``, names, in order."""
    steps = re.findall(r"(>)?\s*([^\s>]+)", selector)

    def fits(node: Node, index: int) -> bool:
        if not _matches(node, _compound(steps[index][1])):
            return False
        if index == 0:
            return True
        up = node.parent
        if steps[index][0]:
            return up is not None and up is not tree.root and fits(up, index - 1)
        while up is not None and up is not tree.root:
            if fits(up, index - 1):
                return True
            up = up.parent
        return False

    return [n for n in tree.root.walk() if fits(n, len(steps) - 1)]


def og_image(tree: Tree) -> str:
    return next((n.attrs.get("content", "") for n in tree.root.walk()
                 if n.tag == "meta" and n.attrs.get("property") == "og:image"), "")


def price_of(text: str) -> float | None:
    """The amount a price text gives; None for オープン価格 or no amount."""
    if "オープン価格" in text:
        return None
    found = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    return float(found.group(0).replace(",", "")) if found else None


def release_of(text: str) -> str | None:
    found = re.search(r"発売日\D{0,20}?(\d{4})\s*年\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?", text)
    if not found:
        return None
    year, month, day = found.groups()
    return date(int(year), int(month), int(day or 1)).isoformat()


def kind_of(maker: dict, text: str) -> str | None:
    return next((kind for pattern, kind in maker["kinds"].items() if re.search(pattern, text)), None)


def read_ld(maker: dict, html: str) -> dict:
    """A product page read by ``page``: its JSON-LD Product and its product data's type."""
    tree = Tree(html)
    product = {}
    for node in tree.root.walk():
        if node.tag == "script" and node.attrs.get("type") == "application/ld+json":
            try:
                data = json.loads("".join(c for c in node.children if isinstance(c, str)), strict=False)
            except ValueError:
                continue
            for thing in data if isinstance(data, list) else [data]:
                if isinstance(thing, dict) and thing.get("@type") == "Product":
                    product = thing
    offers = product.get("offers") or {}
    offer = (offers[0] if isinstance(offers, list) and offers else offers) or {}
    image = product.get("image") or og_image(tree)
    image = image[0] if isinstance(image, list) and image else image
    image = image.get("url", "") if isinstance(image, dict) else image
    kind_text = ""
    at = html.find("var meta = ")
    if at >= 0:
        meta, _ = json.JSONDecoder().raw_decode(html, at + len("var meta = "))
        kind_text = (meta.get("product") or {}).get("type") or ""
    price = offer.get("price")
    return {"name": (product.get("name") or "").strip(), "picture": image or "", "kind": kind_of(maker, kind_text),
            "price": float(price) if price not in (None, "") else None, "currency": offer.get("priceCurrency") or "JPY",
            "ended": 0, "released": None}


def read_fields(maker: dict, html: str) -> dict:
    """A product page read by ``html`` or ``browser``: the elements its entry's ``fields`` name."""
    tree = Tree(html)
    fields = maker["fields"]

    def first(selector, own=False):
        found = select(tree, selector) if selector else []
        return found[0].text(own) if found else ""

    amounts = [price_of(first(selector)) for selector in fields["price"]]
    ended = fields.get("ended") and any("生産完了" in n.text() for n in select(tree, fields["ended"]))
    return {"name": first(fields["name"], own=True), "picture": og_image(tree),
            "kind": kind_of(maker, first(fields["kind"])), "price": next((a for a in amounts if a is not None), None),
            "currency": "JPY", "ended": 1 if ended else 0, "released": release_of(first(fields.get("release")))}


# --- asking the makers ----------------------------------------------------

class Polite:
    """One request at a time, the next at least PAUSE_S after the last one ended."""

    def __init__(self):
        self.last = None

    def __enter__(self):
        if self.last is not None:
            time.sleep(max(0.0, self.last + PAUSE_S - time.monotonic()))
        return self

    def __exit__(self, *exc):
        self.last = time.monotonic()


def fetch(polite: Polite, url: str) -> str:
    with polite:
        try:
            with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=40) as answer:
                return answer.read().decode(answer.headers.get_content_charset() or "utf-8", "replace")
        except HTTPError as error:
            raise Refused(f"HTTP {error.code} at {url}") from None


def pattern(text: str) -> re.Pattern:
    return re.compile("[^/]+".join(re.escape(part) for part in text.split("*")))


def listing(polite: Polite, maker: dict) -> list[str]:
    """The product pages the maker's listing holds, in its order."""
    pages, follow, found = pattern(maker["pages"]), pattern(maker.get("sitemaps") or "*"), []
    queue = [maker["sitemap"]]
    while queue:
        root = ET.fromstring(fetch(polite, queue.pop(0)).encode("utf-8"))
        locs = [e.text.strip() for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "loc" and e.text]
        if root.tag.endswith("sitemapindex"):
            queue += [u for u in locs if follow.fullmatch(u)]
        else:
            found += [u for u in locs if pages.fullmatch(u) and u not in found]
    return found


class Browser:
    """A headless Chromium for one maker: no host but the maker's resolves, and no picture, font or media loads."""

    def __init__(self, host: str):
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(args=[
            f"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE {host}", "--blink-settings=imagesEnabled=false"])
        context = self.browser.new_context(user_agent=USER_AGENT, locale="ja-JP")
        self.page = context.new_page()
        cdp = context.new_cdp_session(self.page)
        cdp.send("Network.enable")
        cdp.send("Network.setBlockedURLs", {"urls": BLOCKED})

    def read(self, polite: Polite, maker: dict, url: str) -> str:
        from playwright.sync_api import Error, TimeoutError
        fields = maker["fields"]
        with polite:
            try:
                answer = self.page.goto(url, wait_until="load", timeout=45000)
                if answer is None or answer.status != 200:
                    raise Refused(f"HTTP {answer.status if answer else 'none'} at {url}")
                try:
                    # until the script has filled in a price, オープン価格 or 生産完了
                    self.page.wait_for_function(
                        "([prices, ended]) => prices.some(s => /\\d|オープン価格/.test(document.querySelector(s)?.textContent || ''))"
                        " || (ended && /生産完了/.test(document.querySelector(ended)?.textContent || ''))",
                        arg=[fields["price"], fields.get("ended")], timeout=10000)
                except TimeoutError:
                    pass  # read what the page shows: no price is オープン価格
                return self.page.content()
            except Error as error:
                raise Refused(f"{type(error).__name__} at {url}: {str(error).splitlines()[0]}") from None
            finally:
                # nothing of this page stays open while the next request is made
                self.page.goto("about:blank")

    def close(self):
        self.browser.close()
        self.playwright.stop()


# --- a run ----------------------------------------------------------------

def update(makers: list[dict], now: datetime) -> dict:
    """Read the listings and the product pages that are due; returns what the run did."""
    polite, at = Polite(), now.isoformat()
    failed: dict[str, str] = {}
    with store.connect() as conn:
        started = {r["maker"] for r in conn.execute("SELECT maker FROM field_news_makers")}
    for maker in makers:
        name = maker["name"]
        try:
            urls = listing(polite, maker)
        except Exception as error:  # one maker must not take the others off the page
            failed[name] = " ".join(f"{type(error).__name__}: {error}".split())
            continue
        first = name not in started
        with store.connect() as conn:
            if first:
                conn.execute("INSERT INTO field_news_makers (maker, first_listed_at) VALUES (?, ?)", (name, at))
            conn.execute("UPDATE field_news_products SET listed = 0 WHERE maker = ?", (name,))
            for url in urls:
                conn.execute("INSERT INTO field_news_products (url, maker, found_at, earlier, listed) VALUES (?, ?, ?, ?, 1)"
                             " ON CONFLICT(url) DO UPDATE SET listed = 1", (url, name, at, int(first)))

    # due pages, never read first, then the longest unread; taken from the makers in turn
    due: dict[str, list[str]] = {}
    with store.connect() as conn:
        rows = conn.execute("SELECT url, maker, read_at FROM field_news_products WHERE listed = 1"
                            " ORDER BY read_at IS NOT NULL, read_at, found_at, url").fetchall()
    configured = {m["name"] for m in makers}
    for r in rows:
        if r["maker"] in configured and r["maker"] not in failed and (r["read_at"] is None or now - datetime.fromisoformat(r["read_at"]) >= REREAD):
            due.setdefault(r["maker"], []).append(r["url"])
    order = []
    while any(due.values()) and len(order) < CAP:
        for maker in makers:
            if due.get(maker["name"]) and len(order) < CAP:
                order.append((maker, due[maker["name"]].pop(0)))
    waiting = sum(len(v) for v in due.values())

    read, browsers = 0, {}
    try:
        for maker, url in order:
            name = maker["name"]
            if name in failed:
                continue
            try:
                if maker["read"] == "browser":
                    if name not in browsers:
                        browsers[name] = Browser(urlsplit(url).hostname)
                    seen = read_fields(maker, browsers[name].read(polite, maker, url))
                elif maker["read"] == "html":
                    seen = read_fields(maker, fetch(polite, url))
                else:
                    seen = read_ld(maker, fetch(polite, url))
            except Exception as error:  # as above
                failed[name] = " ".join(f"{type(error).__name__}: {error}".split())
                continue
            if maker.get("skip") and re.search(maker["skip"], seen["name"]):
                seen["kind"] = None
            with store.connect() as conn:
                conn.execute("UPDATE field_news_products SET read_at = :at, name = :name, picture = :picture, kind = :kind,"
                             " price = :price, currency = :currency, ended = :ended, released = :released WHERE url = :url",
                             dict(seen, at=at, url=url))
            read += 1
    finally:
        for browser in browsers.values():
            browser.close()
    return {"read": read, "waiting": waiting + sum(1 for m, _ in order if m["name"] in failed), "failed": failed}


def rates(currencies: set[str]) -> dict[str, float]:
    """Yen per unit of each currency, at the day's ECB rate."""
    found = {"JPY": 1.0}
    for currency in sorted(currencies - {"JPY"}):
        with urlopen(Request(RATES.format(currency), headers={"User-Agent": USER_AGENT}), timeout=40) as answer:
            found[currency] = float(json.loads(answer.read())[0]["rate"])
    return found


def shown(makers: list[dict]) -> list[dict]:
    """The products the page lists, months newest first, これまでの製品 last; newest first within a month."""
    names = [m["name"] for m in makers]
    with store.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM field_news_products WHERE listed = 1 AND read_at IS NOT NULL AND kind IS NOT NULL"
            f" AND ended = 0 AND name != '' AND maker IN ({','.join('?' * len(names))})", names).fetchall()
    yen = rates({r["currency"] for r in rows if r["price"] is not None})
    products = []
    for r in rows:
        day = r["released"] or datetime.fromisoformat(r["found_at"]).astimezone(JST).date().isoformat()
        month = EARLIER if not r["released"] and r["earlier"] else f"{day[:4]}.{day[5:7]}"
        amount, currency = r["price"], r["currency"]
        if amount is None:
            price = "オープン価格"
        else:
            shown_amount = f"{amount:,.0f}" if amount.is_integer() else f"{amount:,.2f}"
            price = SIGNS[currency] + shown_amount if currency in SIGNS else f"{currency} {shown_amount}"
        products.append({"brand": r["maker"], "name": r["name"], "kind": r["kind"], "currency": currency, "price": price,
                         "jpy": None if amount is None else round(amount * yen[currency]), "month": month, "day": day,
                         "url": r["url"], "src": r["picture"]})
    products.sort(key=lambda p: (p["month"] != EARLIER, p["month"], p["day"], p["name"]), reverse=True)
    return products


def run(out: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    makers = json.loads((CONFIG / "field_news.json").read_text(encoding="utf-8"))["makers"]
    stats = update(makers, now)
    products = shown(makers)
    lines = ["### field-news",
             f"{stats['read']} product pages read; {stats['waiting']} due pages wait for a later run; "
             f"{len(products)} products of {len({p['brand'] for p in products})} makers on the page."]
    lines += [f"- not read this run: {name} ({why})" for name, why in stats["failed"].items()]
    report = "\n".join(lines) + "\n"
    print(report, end="")
    for name, why in stats["failed"].items():
        print(f"::warning title=field-news maker not read::{name}: {why}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(report)
    if not products:
        # an empty page would replace the one already deployed
        print("::error title=field-news::no product to list; nothing was written")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    # "<" is escaped so that no maker's text can end the script element
    data = json.dumps(products, ensure_ascii=False).replace("<", "\\u003c")
    (out / "index.html").write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/[]", data), encoding="utf-8")
    return 0
