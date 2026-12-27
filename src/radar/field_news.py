from __future__ import annotations

import codecs
import gzip
import hashlib
import json
import os
import re
import signal
import string
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from . import store
from .paths import CONFIG

GUIDE = """The field-news pages: the products of makers, one page a field, read from the makers' own sites.

``python -m radar.cli field-news --out DIR [--now ISO]`` reads every configured maker's listing,
reads the product pages that are due and writes the page of every field into ``DIR`` from every
product read so far. When no field lists a product, nothing is written.
``python -m radar.cli field-news --guide`` prints this text and, after it, the brands each field leaves out.

``src/radar/tables/field_news_fields.json`` holds one setting per field under ``fields``, in the order of the pages'
links: ``id``, ``title``, ``eyebrow``, ``lead`` (the line of text), ``kinds`` (each kind with its label,
in the order of the chips), ``fairs`` (whose exhibitor databases name its makers), ``makers`` (the file
under ``src/radar/tables/`` that holds its makers) and ``page`` (the file written). A further field is added by
its setting and its file of makers alone.

A field's file of makers holds one entry per maker under ``makers``, and the brands tried without an entry
under ``left_out``: ``brand``, ``reason``, ``tried`` (each way, with what it ``met``) and ``date``.

``src/radar/tables/field_news_brands.json`` holds the 180 brands the exhibitor database of 秋のヘッドフォン祭 and
ポタフェス gives a website: each with its fairs and its own link where it has one (``entry``: the name of
its entry where that is spelt otherwise). Each of them has one entry or one ``left_out`` in the
headphones' file, ``src/radar/tables/field_news.json``.

An entry holds:

- ``name``: the maker's name, as the page shows it.
- ``shopify`` (optional, true): the site is a Shopify store. No further Shopify store is added: a
  brand whose link leads to one is read from another page of its maker or distributor, or left out.
- ``pause`` (optional): the seconds between one request and the next to the entry's site, where the
  site asks for more than the 3 (iBasso's robots.txt asks for 20). On such a site a redirect is
  followed after the same pause, and a page that gives nothing in its HTML is not shown in the
  browser instead, as the browser asks a page's parts together.
- Where its product addresses are (any of these, in one entry; ``*`` in a pattern stands for one or
  more characters other than ``/``; a link's query is dropped unless the listing page's pattern names
  one with ``?``):
  - ``sitemap`` (one address or a list), ``sitemaps`` (which children of a sitemap index are read;
    all when absent) and ``pages`` (which addresses are product pages; one pattern or a list, of which
    an address must match one). A sitemap robots.txt does not name may be given.
  - ``feeds``: category feeds (RSS or Atom), each an address with ``{page}``, followed page by page;
    ``pages`` filters the items' links.
  - ``lists``: listing pages read in their own HTML. Each gives ``url`` (with ``{page}`` where it is
    paginated, from ``first``, default 1; the pages are followed until one adds no new product
    address, or is gone), optionally ``pages`` (the shape of the product addresses; the entry's
    ``pages`` otherwise), ``within`` (the element the links are taken from), ``between`` (two
    elements: the links between them), ``cards`` (an element per product: the first link of each, for
    colours that are separate addresses), ``holding`` (a pattern over an element's text: of the
    ``within`` elements only those that match, for a menu whose headings alone tell products apart)
    and ``browser: true`` (the page is shown in the browser
    first, with ``wait``, a CSS selector that must be present).
  - ``exclude`` (optional): a pattern over addresses that are left out.
  - ``colours`` (optional): ``of`` (a pattern over the address whose group 1 is the model) and ``strip``
    (the colour code taken out of it); of addresses with the same model only the first is kept.
  - A maker's stored addresses are replaced only by a listing read whole: every sitemap, feed page
    and listing page it gives, to its end. A listing that fails partway, is out of time or gives no
    address changes nothing; a maker not yet listed stays unlisted.
  - A maker's first whole listing marks the addresses it finds これまでの製品; later ones mark a new
    address with the month it was found. A maker whose entry has changed, since its last whole listing,
    in where its product addresses come from (``sitemap``, ``sitemaps``, ``pages``, ``feeds``, ``lists``,
    ``exclude`` or ``colours``) counts its next whole listing as a first listing.
- ``read``: how a product page is read.
  - ``page``: its own HTML. Name, picture, price and currency come from its JSON-LD Product or
    ProductGroup (top level, ``@graph`` or ``WebPage.mainEntity``): the one that has offers, else the
    first Product with no price; a ProductGroup gives its first variant's own price, an
    AggregateOffer its ``lowPrice``. The kind text is the element ``fields.kind`` names, else the
    product type of its product data (``var meta``), else the JSON-LD category.
  - ``html``: its own HTML. The elements named under ``fields`` give the name, the kind text, the
    price, the discontinued mark and 発売日.
  - ``browser``: as ``html``, but read from the page as a headless Chromium shows it once its script
    has filled in the price, or, with no price field, has drawn the name. The browser reaches no host but the maker's own (those of the addresses
    the entry gives) and the further ``hosts`` the entry names, loads no picture, font or media, and
    keeps its cache from page to page.
- ``fields``: ``name`` (element; its own text, or all of it where it has none), or ``title`` (a pattern
  over the page's ``<title>`` whose group 1 is the name, for a model that only the title holds),
  ``kind`` (element), ``price`` (a list of elements; the first that gives an amount wins, else one that
  says オープン価格, else the page gives no price), ``ended``, ``release`` (elements) and ``picture``
  (``select``, ``attr`` and optionally ``match``, a pattern over the attribute, or a list of these, the first that
  gives an address winning; of a ``srcset`` the first address; ``og:image`` where the entry has none).
  A selector is a chain of tags, classes and ids joined by spaces or ``>``.
- ``currency``: the currency of the prices (default JPY); the amount is the one after its sign.
- ``kinds``: patterns over the kind text, each with the kind it gives (one of its field's ``kinds``,
  or null for a product that is not to be shown), tried in order. A product whose kind text matches
  none is not shown. ``skip`` (optional): a pattern over the name; a product it
  matches is not shown.
- ``shop`` (optional): ``link`` (a pattern over the addresses the product page links) and ``price``
  (elements): the price on that shop page.
- ``news`` (optional): the maker's launch news. It gives where its posts are as above (``sitemap``,
  ``feeds`` or ``lists``, with ``pages`` for the posts) and ``body`` (the element holding a post, default
  the whole page; the links and the text are taken from it) and ``alias`` (optional: a pattern and a
  replacement turning an address the post links into the product's address in the listing). A post that
  links exactly one of the maker's product pages gives that product's price and 発売日.
- ``sony_store`` (optional): the address at which Sony's product pages ask the Sony Store for the price.
  A page with a ``sony-store-purchase-lead`` element is followed by one plain request there with the
  product numbers that element gives. The amount of the answer is the page's price, unless the page
  would not show it: the Store has ended the sale (status 40 or 50), does not carry the product (99),
  or hides the price. The page's own price or オープン価格 then stays.
- ``hosts`` (optional): further hosts the browser may reach.

A change in how a product page is read (any key but those of where its addresses come from, ``name``,
``news``, ``shopify`` and ``pause``; the order of ``kinds`` counts) makes each of the maker's pages due until it
has been read by the changed entry; until then its product stays as it was.

What a product page says is read as follows. The price is the amount after ¥ or ￥, or before 円; digits
elsewhere are not a price. オープン価格, オープンプライス, and オープン beside a price label or alone in a
price element are オープン価格; where a page shows both a ¥ price and オープン価格 the ¥ price is
shown. A page that gives neither shows 価格表示なし. Of the amounts the page, a shop page and news posts
give the lowest is shown; an amount is taken over オープン価格, and オープン価格 over no price. 生産完了,
生産終了, 生産終了品 and 販売終了 mark a product discontinued. 発売日 is read from ``発売日`` and 発売時期 (written
``<year>年<month>月<day>日``, with or without the day, or ``<year>/<month>/<day>``) and from
``<year>年<month>月<day>日 発売``. A page is decoded by the character set its answer or its ``meta``
names; Shift_JIS, by any of its eight labels, as cp932, and EUC-JP with its ① and Ⅱ.

What the runs read accumulates in radar's database (tables ``field_news_makers``,
``field_news_products``, ``field_news_posts``, ``field_news_rates`` and ``field_news_empty``). A maker in two fields is kept
apart in each: the headphones are stored under the maker's and the pages' bare names, every other field
under ``<id>|`` and the name. The field is no part of the stored entry. A listing is read on every
run. A product page is read when its address first appears in the listing, then again once its last
reading is 7 days old, or when it was last read by another way of reading than its entry now gives; at
most 150 a run for each site, the rest waiting for later runs, and a page due
again comes before a page never read. Where one site serves two fields, its pages are taken from the
fields in turn, among the pages due again and then among those never read.

Sites are read side by side. To one site there is one request at a time, at least 3 seconds apart (more
where an entry of the site gives a ``pause``); the
requests a page shown in the browser makes for its own parts may be open together, and one browser page
is open at a time. A site is a host: brands on one host are one site, and all Shopify stores together are
one site. Makers that share a site are read one after another, and the run's summary gives each group's
time and the due pages it left.

All reading of a run has 20 minutes (``RUN_S``); a request is begun only while the longest it
may take fits in what is left (40 s for a plain request, over its whole answer; 60 s for a browser
reading: 45 s to load, 10 s to wait for the fields, 5 s to leave; past it the browser is ended, as some
calls on a page take no limit, and the next page gets a new one). Past the 20 minutes the page is
written from what is stored.

Failures are handled by their cause, and the run's summary counts the skipped pages by maker and cause:

- Refused (HTTP 403, 429, 503): no alternative; the maker is not asked again in the run, in any field
  that reads it from the same site. A 429 from one
  Shopify store stops all Shopify stores for the run, and the summary names each.
- Gone (HTTP 404, 410): the page is skipped, the maker's other pages are read; it is asked again 7
  days later, if its listing keeps it.
- Another answer, a timeout, a connection or name error, or the browser's navigation interrupted: the
  page is asked once more later in the run, and skipped if that fails too (the next run asks again).
- Read but nothing found, data that does not parse, or a character set Python does not know: a page
  read from its HTML is shown in the browser instead, and skipped if that fails too.

These hold for every page a run asks: listing pages, sitemaps and feeds (a listing that fails is asked
once more, whole, after the other makers'), news posts, shop pages and product pages. A product whose
shop page fails for a cause other than gone is not stored: what was read of it before stays, and it is
read again with its shop page. The same holds for the request to the Sony Store.

The yen rate of each other currency is stored when read; a run that cannot read one uses the last stored,
and a currency never read shows its amount in its own currency, in no price range.

A run keeps, for each maker with nothing on the page, since when that is so; having a product again ends
it. Once a maker has stood empty for 3 days, each run names it, with since when and what the run met at
its site, in one error annotation for all such makers, which the run's page on GitHub shows without its
logs. It changes nothing else: the pages are written and the run's exit code is the same. The product
page names no such maker.


Guide: reading a maker (for whoever adds one; the run does not follow it)
=========================================================================

A site counts as readable only once it has answered the reader's own request in several separate jobs
on GitHub's runners, each job's outbound address noted: that is where the runs ask it, the runners'
addresses differ, and a site that answers from a desk may refuse them.

The decision tree, drawn from the 34 makers that were tried:

1. Is there a site of the maker that lists its products of the field? Try the maker's Japanese site,
   then its global site, then its own shop, then the Japanese distributor's brand page or shop.
   - None found: not readable (愛達声 / Adastracoustic).
   - The site lists none: no headphones (COMPLY, CHORD, iFi audio, ESOTERIC, Audioengine, ミミハグ).
   - A shop of other makers' products is not a maker (Linsoul).
2. Where are its product addresses?
   - A sitemap: robots.txt's ``Sitemap:`` lines, then ``/sitemap.xml`` and the locale's own sitemap,
     which robots.txt may not name (ソニー, Denon, Bowers & Wilkins, SHURE). Several page patterns where
     one would take other products (SHURE, Bowers & Wilkins). The maker's own shop may have the
     sitemap (ASHIDAVOX, Fosi Audio, MADOO, Acoustune news).
   - A category feed (FOSTEX).
   - Listing pages in their HTML (PHILIPS AUDIO, EDIFIER, beyerdynamic, NICEHCK, Questyle, Acoustune,
     Audeze, Focal Professional, Astell&Kern, NOBUNAGA Labs, ddHiFi, Skullcandy), pagination followed
     until it adds nothing new.
   - Listing pages shown only in the browser, with further hosts (Panasonic, RØDE).
3. How is a product page read?
   - Its own HTML holds the fields: ``html`` (most makers).
   - Its JSON-LD Product holds name, price and currency: ``page`` (final, ddHiFi).
   - Its fields appear only once its script runs: ``browser``, with the further hosts its data comes
     from (Audio-Technica, Panasonic, RØDE).
   - Its content is on a hosted builder with no stable selector, even in the browser: not readable (em).
4. Where is each field?
   - Name: an element, or the model taken from the title (PHILIPS AUDIO, MADOO, Questyle, Acoustune).
   - Kind: the category label, the breadcrumb, the title, the address's category, or the model prefix.
   - Price: the amount after ¥ or before 円; オープン価格 and its spellings; none is 価格表示なし. Some
     makers give it only in a launch news post (Astell&Kern, Acoustune, MADOO) or on a shop (FOSTEX).
   - Discontinued: 生産完了, 生産終了, 生産終了品, 販売終了, or a mark in the name.
   - 発売日: the page, the listing card (Panasonic's, not read), or the launch news post. Many makers
     give none.
   - Picture: ``og:image``, unless it is absent or the site's logo; then an element of the page.
   - Colours: one product per listing card (Skullcandy), or the model without its colour code
     (PHILIPS AUDIO).

The brands of the two fairs (2026-12-24), where the tree met more:

- robots.txt forbids the reader or Claude: the site is not read; another site of the brand is looked
  for (MOONDROP: the maker's global site), and with none the brand is left out.
- The link leads to a Shopify store: look for the maker's own page that is not one (SENNHEISER's
  professional site, ZMF headphones at a distributor, ROSESELSA's own site).
- Many brands share one distributor's page template (mixwave, knicom, mimisola, aiuto): each
  brand has its own entry, whose listing is the distributor's page of that brand. Brands on one host
  are one site.
- A refusal (403, 429, 503) is not asked again: the way is written down as tried.
- A service that makes no product of its own is not a maker (GREEN FUNDING, NeSTREAM LIVE).

The first 34 makers tried, each with the branch it took (2026-12-14); those left out are listed after
this text:
Readable (an entry in ``src/radar/tables/field_news.json``):

- ASHIDAVOX: the maker's shop (ashidavox.shop, Shopify). Sitemap index, child sitemaps ``sitemap_products_*``, ``html``. The name and the kind come from the product title; ear pads, cables, plugs and microphones are left out by ``skip``. Price ¥ from the price block.
- NICEHCK: its Japanese site has no product sitemap; the listing page /earphones/ read in its HTML (``within`` the entry body), ``html``. The pages carry no ``og:image``, so the picture is the first image of the entry body. No price on the pages: 価格表示なし. Every product there is a wired earphone.
- Questyle: the listing page of the earphones, ``html``. The name is taken from the ``<title>`` (a page calls its model by another spelling in its heading); the Qlink accessory is left out by ``skip``. 価格表示なし. The global store would read by ``page`` with USD prices; the Japanese site was kept.
- Fosi Audio: the Japanese shop fosiaudio.co.jp, sitemap, ``html``, ¥ prices. Its heading holds the name inside a child element, so the name is the heading's whole text. Amplifiers, DACs, cables and pads are left out by ``skip``. The global site would read by ``page`` once the reader takes the Product or ProductGroup that has offers, in USD.
- ddHiFi: the English site's category listing /earphones/ (paginated), ``page`` (JSON-LD under ``@graph``), currency USD. Cables, pads, bags and adapters are left out by ``skip``.
- FOSTEX: category feeds of headphones and earphones, followed page by page, ``html``. Current models carry no price on fostex.jp: the price is on the shop page that the product's 購入する link leads to (``shop``); オープン価格 and 生産完了 are read from the product page.
- Audeze: the brand listing of the Japanese importer kanjitsu.com, plain HTML, no pagination, ``html``. The kind is from the product's スタイル line, or from ELECTROSTATIC HP in the page's title for the two electrostatic models, which have no such line; the picture is from the slideshow, as there is no ``og:image``.
- Focal Professional: the brand page of the importer minet.jp (the section of headphones), ``html``. The picture is an upload image of the page, as ``og:image`` is absent. The page shows オープンプライス by style while its HTML holds a tax-included amount; the amount shown to a reader is the one read.
- RØDE: the importer's shop brand.ginichi.site; its listing is shown in the browser (the page fills in its goods itself) and its product pages are read in the browser, which needs storage.googleapis.com as a further host. Alternative not taken: rode.com/ja-jp reads by ``page`` but gives no price.
- NOBUNAGA Labs: the maker's shop wisetechdirect.jp, listing category page, ``html``; outlet items, accessories and cables are left out by ``skip``. The site www.wisetech.co.jp lists the same earphones without prices and was not used.
- Astell&Kern: the listing of the importer iriver.jp (the in-ear monitors' section, between two anchors), ``html``. The product pages give no price or 発売日; both come from the launch news (``news``).
- Acoustune: the listing /product, ``html``; non-product pages of the same address shape are left out by ``exclude``. The name is from the ``<title>``. The pages give no price; オープン価格 and 発売日 come from the launch news (``news``, from the sitemap); a post's body is its rich-content block, because the menu around it links every product.
- MADOO: sitemap of its pages, ``html``; the name is from the ``<title>``. Price and 発売日 come from the launch news (``news``, from the sitemap, whose posts are under /news01/); a post writes a product's address without /product/, which ``alias`` turns into the listing's. Accessories (ACT, MDX models) are left out by ``skip``.
- ソニー: sony.jp/sitemap.xml (robots.txt names another), the headphones' product pages, ``html``. The price is the Sony Store price, else the outline price, else the first model's. The pages come in two layouts: the older holds the Store's price in its HTML; the newer says オープン価格 and its script asks the Store (``sony_store``). No 発売日 on the pages. Accessories (MUC, HAC, EP models) are left out by ``skip``.
- Panasonic: the listing is shown in the browser and the product pages are read in the browser, both needing the further host that serves the price data. The ``wait`` selector names the product anchors, not the shop's. The Technics models of the same listing (EAH-) are left out by ``exclude``. The listing card's 発売日 is not read.
- AVIOT: sitemap of its product posts, ``html``. The kind is from the model prefix (TE-, CE-, WA-). The accessory pages (AC-) are left out by ``exclude``: one answered 429 on 2026-12-24 where the pages beside it answered 200, and a refusal stops the maker for the run. The pages are hand-built one by one and their ``og:image`` is the site's logo, so the picture is the page's own product or hero image where it has one under one of the usual names (a list of two readings: an ``img`` and a ``source``'s ``srcset``); most collaboration pages name theirs otherwise, and show no picture.
- radius: sitemap of its products, ``html``. The name, kind and price are taken from the page's main block, not the specification table. Where the main block gives a ¥ price and the table says オープン価格, the ¥ price is shown. 発売日 is read from the ``DATE 発売`` form.
- FiiO: sitemap of its products, ``html``. The page's specification table holds the kind, the price, 販売終了 and 発売時期. Amplifiers and DACs are left out by the kind patterns.
- Skullcandy: the listing pages of earbuds and of wireless headphones, one product per listing card (the colours of a card are other addresses of the same product; the site gives some colours cards of their own), ``html``. The kind is from the body's タイプ and 接続 lines (the pages of Dime 360 and Smokin' Buds 360 carry no such line, so they are not shown). The sale price comes before the list price. SOLD OUT is stock, not 生産完了.
- Denon: the Japanese sitemap_0.xml, pages of its AH models, ``html``. No price on the pages: 価格表示なし. 生産終了 is read from the breadcrumb.
- Bowers & Wilkins: the Japanese sitemap_0.xml, with two page patterns (over-ear headphones and wireless earbuds), ``html``. 価格表示なし.
- PHILIPS AUDIO: the latest headphones listing, paginated, ``html``. A model's colours are separate addresses; the model with its colour code stripped is one product, and only the first colour's page is read. The name is the model from the ``<title>``. 価格表示なし.
- SHURE: the ja-JP sitemap index and its children, with two page patterns (headphones, earphones), ``html``. 価格表示なし.
- EDIFIER: five category listing pages (no pagination), ``html``. The listing's product block is the one place its product links are (the menu around it links other makers' speakers); it writes a product address as /jp/p/... on most pages and /int/jp/p/... on one, both serve the page, so both shapes are product addresses. Models no longer sold show 価格表示なし.
- beyerdynamic: four category pages (open, semi-open, closed, in-ear; /page/2/ is 404 for small categories, so each is one address), ``html``. The picture is from the gallery, as ``og:image`` is the site logo. 価格表示なし.

Tried and not among the two fairs' brands:

- ESOTERIC: esoteric.jp (robots.txt, the sitemap of 4,202 addresses with 299 product sections, the category page of 15 categories) lists source components, amplifiers, cables and Tannoy speakers; no address or category names a headphone or earphone. 0 of 299. At the fair it appears as TEAC / ESOTERIC; TEAC (the headphone amplifier maker, whose HP-F200 is discontinued) was also checked, and it is a separate brand with no entry.
"""


def guide() -> str:
    lines = [GUIDE, "Left out (``left_out``), with every way tried and what it met:"]
    for field in field_settings():
        lines += ["", f"{field['id']} (src/radar/tables/{field['makers']}):", ""]
        for item in field_file(field)["left_out"]:
            ways = "; ".join(f"{t['way']}: {t['met']}" for t in item["tried"])
            lines.append(f"- {item['brand']}: {item['reason']}. {ways} ({item['date']})")
    return "\n".join(lines) + "\n"


TEMPLATE = Path(__file__).with_name("field_news.html")
USER_AGENT = "Mozilla/5.0 (compatible; field-news maker reader)"
RATES = "https://api.frankfurter.dev/v2/providers/ecb/rates?base={}&quotes=JPY"
JST = timezone(timedelta(hours=9))
PAUSE_S = 3.0           # between one request and the next
MOVES = 5
EMPTY_AFTER = timedelta(days=3)
REREAD = timedelta(days=7)
CAP = 150
NEWS_CAP = 60
RUN_S = 20 * 60
PLAIN_S = 40
LOAD_MS, FIELDS_MS, LEAVE_MS = 45000, 10000, 5000
BROWSER_S = (LOAD_MS + FIELDS_MS + LEAVE_MS) // 1000
MAX_PAGES = 60
EARLIER = "これまでの製品"
ADDRESS_KEYS = ("sitemap", "sitemaps", "pages", "feeds", "lists", "exclude", "colours")
OTHER_KEYS = ("name", "news", "shopify", "pause")
STORE_UNSHOWN = ("40", "50", "99")
SIGNS = {"JPY": "¥", "USD": "$"}  # any other currency shows its code
# What the browser does not load: pictures, fonts and media.
BLOCKED = [f"*.{ext}*" for ext in ("jpg", "jpeg", "png", "webp", "gif", "avif", "svg", "ico", "woff", "woff2",
                                   "ttf", "otf", "eot", "mp4", "webm", "mov", "m4v", "m3u8", "mp3", "m4a", "ogg", "wav")]
SHIFT_JIS = {"csshiftjis", "ms932", "ms_kanji", "shift-jis", "shift_jis", "sjis", "windows-31j", "x-sjis"}
ENDED = re.compile("生産完了|生産終了|販売終了")

REFUSED, GONE, AGAIN, NOTHING, PARSE, CHARSET, TIME = "refused", "gone", "again", "nothing", "parse", "charset", "time"


SHOPIFY = "Shopify stores"
DATABASE = threading.Lock()


class Moved(Exception):
    def __init__(self, url: str):
        super().__init__(url)
        self.url = url


class Stay(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise Moved(newurl)


class ReadError(Exception):
    def __init__(self, kind: str, why: str, status: int | None = None):
        super().__init__(why)
        self.kind, self.why, self.status = kind, why, status


@contextmanager
def database():
    with DATABASE, store.connect() as conn:
        yield conn


def of_status(code: int, url: str) -> ReadError:
    kind = REFUSED if code in (403, 429, 503) else GONE if code in (404, 410) else AGAIN
    return ReadError(kind, f"HTTP {code} at {url}", code)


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


def title_of(tree: Tree) -> str:
    return next((n.text() for n in tree.root.walk() if n.tag == "title"), "")



AMOUNT = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
OPEN = re.compile(r"オープン\s*(?:価格|プライス)|(?:価格|定価|料金)[\s:：]{0,6}オープン(?!\w)|^\s*オープン\s*$")
CURRENCY_SIGNS = {"USD": r"(?:US)?\$", "GBP": "£", "EUR": "€", "CNY": r"(?:CN)?¥|元|RMB"}


def price_text(text: str, currency: str = "JPY") -> tuple[float | None, bool]:
    text = unicodedata.normalize("NFKC", text)
    if currency == "JPY":
        found = re.search(rf"¥\s*{AMOUNT}|{AMOUNT}\s*円", text)
    else:
        sign = CURRENCY_SIGNS.get(currency, re.escape(currency))
        found = re.search(rf"(?:{sign})\s*{AMOUNT}", text)
    if found:
        return float(next(g for g in found.groups() if g).replace(",", "")), False
    return None, bool(OPEN.search(text))


def release_of(text: str) -> str | None:
    text = unicodedata.normalize("NFKC", text)
    day = r"(\d{4})\s*年\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?"
    numbers = r"(\d{4})\s*[/.]\s*(\d{1,2})\s*[/.]\s*(\d{1,2})(?!\d)"
    found = (re.search(rf"発売(?:日|時期)\D{{0,20}}?(?:{day}|{numbers})", text)
             or re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*発売(?![日時])", text))
    if not found:
        return None
    year, month, day_ = ([g for g in found.groups() if g] + [None])[:3]
    try:
        return date(int(year), int(month), int(day_ or 1)).isoformat()
    except ValueError:
        return None


def kind_of(maker: dict, text: str) -> str | None:
    return next((kind for pattern, kind in maker["kinds"].items() if re.search(pattern, text)), None)


def read_prices(texts, currency: str = "JPY") -> tuple[float | None, int]:
    seen_open = False
    for text in texts:
        amount, said_open = price_text(text, currency)
        if amount is not None:
            return amount, 0
        seen_open = seen_open or said_open
    return None, int(seen_open)


def absolute(url: str, base: str) -> str:
    url = urljoin(base, url.strip()) if url else ""
    return "https://" + url[len("http://"):] if url.startswith("http://") and base.startswith("https://") else url


def picture_of(maker: dict, tree: Tree, base: str) -> str:
    spec = (maker.get("fields") or {}).get("picture")
    if not spec:
        return absolute(og_image(tree), base)
    for one in [spec] if isinstance(spec, dict) else spec:
        attr, shape = one.get("attr", "src"), one.get("match", "")
        for node in select(tree, one["select"]):
            value = node.attrs.get(attr) or ""
            if attr.endswith("srcset"):
                value = (value.split(",")[0].split() or [""])[0]
            if value and not value.startswith("data:") and re.search(shape, value):
                return absolute(value, base)
    return ""


def json_ld(tree: Tree) -> list[dict]:
    things = []

    def add(thing):
        if isinstance(thing, list):
            for item in thing:
                add(item)
        elif isinstance(thing, dict):
            things.append(thing)
            add(thing.get("@graph"))
            main = thing.get("mainEntity")
            if isinstance(main, (dict, list)):
                add(main)

    for node in tree.root.walk():
        if node.tag == "script" and node.attrs.get("type") == "application/ld+json":
            try:
                add(json.loads("".join(c for c in node.children if isinstance(c, str)), strict=False))
            except ValueError:
                continue
    return things


def types_of(thing: dict) -> list[str]:
    kind = thing.get("@type")
    return kind if isinstance(kind, list) else [kind]


def offer_price(offers) -> tuple[float | None, str | None]:
    for offer in offers if isinstance(offers, list) else [offers]:
        if not isinstance(offer, dict):
            continue
        spec = offer.get("priceSpecification")
        spec = spec[0] if isinstance(spec, list) and spec else spec
        for value in (offer.get("price"), spec.get("price") if isinstance(spec, dict) else None, offer.get("lowPrice")):
            try:
                if value not in (None, ""):
                    return float(str(value).replace(",", "")), offer.get("priceCurrency")
            except ValueError:
                continue
    return None, None


def product_in(things: list[dict]) -> tuple[dict, float | None, str | None]:
    products = [t for t in things if {"Product", "ProductGroup"} & set(types_of(t))]
    for thing in products:
        price, currency = None, None
        if "ProductGroup" in types_of(thing):
            variants = thing.get("hasVariant")
            variants = variants if isinstance(variants, list) else [variants] if variants else []
            if variants and isinstance(variants[0], dict):
                price, currency = offer_price(variants[0].get("offers"))
        if price is None:
            price, currency = offer_price(thing.get("offers"))
        if price is not None:
            return thing, price, currency
    return (products[0] if products else {}), None, None


def clean_name(maker: dict, tree: Tree, name: str) -> str:
    pattern = (maker.get("fields") or {}).get("title")
    if pattern:
        found = re.search(pattern, title_of(tree))
        return " ".join(found.group(1).split()) if found else ""
    return name


def read_ld(maker: dict, html: str, url: str = "") -> dict:
    tree = Tree(html)
    fields = maker.get("fields") or {}
    product, price, currency = product_in(json_ld(tree))
    image = product.get("image")
    image = image[0] if isinstance(image, list) and image else image
    image = image.get("url", "") if isinstance(image, dict) else image
    kind_text = ""
    if fields.get("kind"):
        found = select(tree, fields["kind"])
        kind_text = found[0].text() if found else ""
    else:
        at = html.find("var meta = ")
        if at >= 0:
            try:
                meta, _ = json.JSONDecoder().raw_decode(html, at + len("var meta = "))
            except ValueError as error:
                raise ReadError(PARSE, f"the page's data does not parse: {error}") from None
            kind_text = (meta.get("product") or {}).get("type") or ""
        kind_text = kind_text or str(product.get("category") or "")
    ended = fields.get("ended") and any(ENDED.search(n.text()) for n in select(tree, fields["ended"]))
    picture = picture_of(maker, tree, url) if fields.get("picture") or not image else absolute(image, url)
    return {"name": clean_name(maker, tree, (product.get("name") or "").strip()), "picture": picture,
            "kind": kind_of(maker, kind_text), "price": price, "open_price": 0,
            "currency": currency or maker.get("currency") or "JPY",
            "ended": 1 if ended else 0, "released": release_of(_first_text(tree, fields.get("release")))}


def _first_text(tree: Tree, selector, own=False) -> str:
    found = select(tree, selector) if selector else []
    return (found[0].text(own) or found[0].text()) if found else ""


def read_fields(maker: dict, html: str, url: str = "") -> dict:
    """A product page read by ``html`` or ``browser``: the elements its entry's ``fields`` name."""
    tree = Tree(html)
    fields = maker["fields"]
    currency = maker.get("currency") or "JPY"
    name = _first_text(tree, fields.get("name"), own=True)
    price, open_price = read_prices([_first_text(tree, selector) for selector in fields.get("price", [])], currency)
    ended = fields.get("ended") and any(ENDED.search(n.text()) for n in select(tree, fields["ended"]))
    return {"name": clean_name(maker, tree, name), "picture": picture_of(maker, tree, url),
            "kind": kind_of(maker, _first_text(tree, fields.get("kind"))), "price": price, "open_price": open_price,
            "currency": currency, "ended": 1 if ended else 0, "released": release_of(_first_text(tree, fields.get("release")))}


def parse_page(maker: dict, html: str, url: str) -> dict:
    seen = (read_ld if maker["read"] == "page" else read_fields)(maker, html, url)
    if not seen["name"]:
        raise ReadError(NOTHING, f"no name found at {url}")
    return seen


# --- asking the makers ----------------------------------------------------

class Polite:

    def __init__(self, pause: float = 0.0):
        self.last, self.lock, self.pause = None, threading.Lock(), pause

    def __enter__(self):
        self.lock.acquire()
        if self.last is not None:
            time.sleep(max(0.0, self.last + max(PAUSE_S, self.pause) - time.monotonic()))
        return self

    def __exit__(self, *exc):
        self.last = time.monotonic()
        self.lock.release()


class Budget:
    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        return self.end - time.monotonic()

    def allows(self, need: float) -> bool:
        return self.left() >= need


def download(url: str, deadline_s: float | None = None, follow: bool = True) -> tuple[bytes, str | None, str]:
    deadline_s = PLAIN_S if deadline_s is None else deadline_s
    started, box = time.monotonic(), {}
    asked = url if url.isascii() else quote(url, safe=string.punctuation)

    def work():
        try:
            ask = urlopen if follow else build_opener(Stay).open
            with ask(Request(asked, headers={"User-Agent": USER_AGENT}), timeout=deadline_s) as answer:
                sock = getattr(getattr(answer.fp, "raw", None), "_sock", None)
                chunks = []
                while True:
                    left = deadline_s - (time.monotonic() - started)
                    if left <= 0:
                        raise TimeoutError("the answer did not end in time")
                    if sock is not None and not answer.isclosed():
                        sock.settimeout(left)
                    chunk = answer.read1(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                box["answer"] = (b"".join(chunks), answer.headers.get_content_charset(), answer.geturl())
        except BaseException as error:
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(max(0.0, deadline_s - (time.monotonic() - started)))
    if thread.is_alive():
        raise ReadError(AGAIN, f"timeout: no whole answer in {deadline_s:g} s at {url}")
    error = box.get("error")
    if error is None:
        return box["answer"]
    if isinstance(error, HTTPError):
        raise of_status(error.code, url) from None
    if isinstance(error, (TimeoutError, OSError, URLError, HTTPException)):
        reason = getattr(error, "reason", error)
        label = "timeout" if isinstance(error, TimeoutError) or isinstance(reason, TimeoutError) else "connection or name error"
        raise ReadError(AGAIN, f"{label} at {url}: {type(reason).__name__}: {reason}") from None
    raise error


def decode(body: bytes, header_charset: str | None, url: str = "") -> str:
    label = header_charset
    if not label:
        found = re.search(rb"<meta[^>]+?charset\s*=\s*[\"']?\s*([\w.:-]+)", body[:4096], re.I)
        label = found.group(1).decode("ascii") if found else "utf-8"
    label = label.strip().lower()
    name = "cp932" if label in SHIFT_JIS else label
    try:
        if codecs.lookup(name).name == "euc_jp":
            name = "euc_jis_2004"
    except LookupError:
        raise ReadError(CHARSET, f"unknown character set {label} at {url}") from None
    return body.decode(name, "replace")


class Reader:
    def __init__(self, makers=()):
        self.budget, self.begun = Budget(RUN_S), []
        self.shopify = {host_of(a) for m in makers if m.get("shopify") for a in addresses_of(m)}
        self.shopify_refused = None
        self.pauses: dict[str, float] = {}
        for m in makers:
            for address in addresses_of(m) if m.get("pause") else []:
                site = self.site(address)
                self.pauses[site] = max(m["pause"], self.pauses.get(site, 0))
        self.gates: dict[str, Polite] = {}
        self.lock = threading.Lock()
        self.thread = None
        self.playwright, self.browsers, self.open = None, {}, None

    def site(self, url: str) -> str:
        host = host_of(url)
        return SHOPIFY if host in self.shopify else host

    def _ask(self, url: str, ask):
        site = self.site(url)
        with self.lock:
            gate = self.gates.setdefault(site, Polite(self.pauses.get(site, 0.0)))
        with gate:
            if site == SHOPIFY and self.shopify_refused:
                raise ReadError(REFUSED, f"{url} not asked: {self.shopify_refused}")
            try:
                return ask()
            except ReadError as error:
                if site == SHOPIFY and error.status == 429:
                    self.shopify_refused = f"a Shopify store answered 429 ({error.why})"
                raise

    def _begin(self, need: float, url: str):
        if not self.budget.allows(need):
            raise ReadError(TIME, f"the run's time is spent; {url} not asked")
        self.begun.append((url, self.budget.left()))

    def fetch(self, url: str) -> tuple[bytes, str | None, str]:
        def ask():
            self._begin(PLAIN_S, at)
            return download(at, follow=self.site(at) not in self.pauses)

        at = url
        for _ in range(MOVES + 1):
            try:
                return self._ask(at, ask)
            except Moved as moved:
                at = moved.url
        raise ReadError(AGAIN, f"too many redirects at {url}")

    def text(self, url: str) -> tuple[str, str]:
        body, charset, final = self.fetch(url)
        return decode(body, charset, url), final

    def xml(self, url: str) -> ET.Element:
        body = self.fetch(url)[0]
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        try:
            return ET.fromstring(body)
        except ET.ParseError as error:
            raise ReadError(PARSE, f"not XML at {url}: {error}") from None

    def browse(self, maker: dict, url: str, wait: str | None = None) -> str:
        with self.lock:
            if self.thread is None:
                self.thread = ThreadPoolExecutor(max_workers=1)
        return self._ask(url, lambda: self.thread.submit(self._show, maker, url, wait).result())

    def _show(self, maker: dict, url: str, wait: str | None) -> str:
        self._begin(BROWSER_S, url)
        name = key_of(maker)
        if self.open not in (None, name) and self.open in self.browsers:
            self.browsers[self.open].shut_page()
        if name not in self.browsers:
            if self.playwright is None:
                from playwright.sync_api import sync_playwright
                self.playwright = sync_playwright().start()
            self.browsers[name] = Browser(hosts_of(maker), self.playwright)
        self.open = name
        try:
            return self.browsers[name].read(maker, url, wait)
        finally:
            if self.browsers[name].ended:
                del self.browsers[name]

    def _shut(self):
        for browser in self.browsers.values():
            browser.close()
        self.browsers, self.open = {}, None
        if self.playwright is not None:
            self.playwright.stop()
            self.playwright = None

    def close(self):
        if self.thread is not None:
            self.thread.submit(self._shut).result()
            self.thread.shutdown()
            self.thread = None


def host_of(url: str) -> str:
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1].lower().removeprefix("www.")
    return host.removesuffix({"http": ":80", "https": ":443"}.get(parts.scheme, ":"))


def addresses_of(maker: dict) -> list[str]:
    addresses = []
    for spec in (maker, maker.get("news") or {}):
        for key in ("sitemap", "feeds", "pages"):
            value = spec.get(key) or []
            addresses += [value] if isinstance(value, str) else value
        addresses += [item["url"] for item in spec.get("lists") or []]
    return [a for a in addresses if a.startswith("http")]


def hosts_of(maker: dict) -> list[str]:
    hosts = [urlsplit(a).hostname for a in addresses_of(maker)]
    return list(dict.fromkeys([h for h in hosts if h] + list(maker.get("hosts") or [])))


class Browser:
    ended = False

    def __init__(self, hosts: list[str], playwright=None):
        from playwright.sync_api import sync_playwright
        self.shared = playwright is not None
        self.playwright = playwright or sync_playwright().start()
        rules = "MAP * ~NOTFOUND, " + ", ".join(f"EXCLUDE {host}" for host in hosts)
        self.browser = self.playwright.chromium.launch(args=[f"--host-resolver-rules={rules}", "--blink-settings=imagesEnabled=false"])
        processes = self.browser.new_browser_cdp_session().send("SystemInfo.getProcessInfo")["processInfo"]
        self.pid = next(p["id"] for p in processes if p["type"] == "browser")
        self.page = None
        with self.bounded():
            self.context = self.browser.new_context(user_agent=USER_AGENT, locale="ja-JP")
            self.open_page()

    @contextmanager
    def bounded(self):
        cut = threading.Event()

        def end():
            self.ended = True
            cut.set()
            os.kill(self.pid, signal.SIGKILL)

        timer = threading.Timer(BROWSER_S, end)
        timer.daemon = True
        timer.start()
        try:
            yield cut
        finally:
            timer.cancel()

    def open_page(self):
        if self.page is not None:
            try:
                self.page.close()
            except Exception:
                pass
        self.page = self.context.new_page()
        cdp = self.context.new_cdp_session(self.page)
        cdp.send("Network.enable")
        cdp.send("Network.setBlockedURLs", {"urls": BLOCKED})

    def shut_page(self):
        if self.page is not None:
            try:
                with self.bounded():
                    self.page.close()
            except Exception:
                pass
            self.page = None

    def read(self, maker: dict, url: str, wait: str | None = None) -> str:
        with self.bounded() as cut:
            try:
                return self._read(maker, url, wait)
            except Exception:
                if cut.is_set():
                    raise ReadError(AGAIN, f"timeout: the browser gave no answer in {BROWSER_S} s at {url}") from None
                raise

    def _read(self, maker: dict, url: str, wait: str | None) -> str:
        from playwright.sync_api import Error, TimeoutError as BrowserTimeout
        fields = maker.get("fields") or {}
        if self.page is None:
            self.open_page()
        try:
            try:
                answer = self.page.goto(url, wait_until="load", timeout=LOAD_MS)
            except BrowserTimeout:
                raise ReadError(AGAIN, f"timeout: the page did not load in {LOAD_MS // 1000} s at {url}") from None
            if answer is None:
                raise ReadError(AGAIN, f"no answer at {url}")
            if answer.status != 200:
                raise of_status(answer.status, url)
            try:
                if wait:
                    self.page.wait_for_selector(wait, state="attached", timeout=FIELDS_MS)
                elif fields.get("price"):
                    # until the script has filled in a price, オープン価格 or 生産完了
                    self.page.wait_for_function(
                        "([prices, ended]) => prices.some(s => /\\d|オープン/.test(document.querySelector(s)?.textContent || ''))"
                        " || (ended && /生産(完了|終了)|販売終了/.test(document.querySelector(ended)?.textContent || ''))",
                        arg=[fields["price"], fields.get("ended")], timeout=FIELDS_MS)
                elif fields.get("name"):
                    self.page.wait_for_selector(fields["name"], state="attached", timeout=FIELDS_MS)
            except BrowserTimeout:
                pass
            return self.page.content()
        except Error as error:
            message = str(error).splitlines()[0]
            net = re.search(r"net::ERR_\w+", message)
            label = "navigation interrupted" if "interrupted" in message else net.group(0) if net else type(error).__name__
            raise ReadError(AGAIN, f"{label} at {url}: {message}") from None
        finally:
            # nothing of this page stays open while the next request is made
            try:
                self.page.goto("about:blank", timeout=LEAVE_MS)
            except Exception:
                self.open_page()

    def close(self):
        try:
            with self.bounded():
                self.browser.close()
        except Exception:
            pass
        if not self.shared:
            self.playwright.stop()



def pattern(text: str) -> re.Pattern:
    return re.compile("[^/]+".join(re.escape(part) for part in text.split("*")))


def patterns(value) -> list[re.Pattern]:
    return [pattern(p) for p in ([value] if isinstance(value, str) else value or [])]


BARE_FIELD = "headphones"


class Maker(dict):
    def __init__(self, entry: dict, field: str):
        super().__init__(entry)
        self.field = field


def stored(field: str, value: str) -> str:
    return value if field == BARE_FIELD else f"{field}|{value}"


def field_of(maker: dict) -> str:
    return getattr(maker, "field", BARE_FIELD)


def key_of(maker: dict, value: str | None = None) -> str:
    return stored(field_of(maker), maker["name"] if value is None else value)


def address_of(maker: dict, key: str) -> str:
    return key.removeprefix(stored(field_of(maker), ""))


def label_of(maker: dict) -> str:
    return maker["name"] if field_of(maker) == BARE_FIELD else f"{maker['name']} ({field_of(maker)})"


def field_settings() -> list[dict]:
    return json.loads((CONFIG / "field_news_fields.json").read_text(encoding="utf-8"))["fields"]


def field_file(field: dict) -> dict:
    return json.loads((CONFIG / field["makers"]).read_text(encoding="utf-8"))


def as_list(value) -> list:
    return [value] if isinstance(value, str) else list(value or [])


def sitemap_addresses(reader: Reader, spec: dict) -> list[str]:
    pages = patterns(spec.get("pages"))
    follow = patterns(spec.get("sitemaps")) or [re.compile(".*")]
    found, queue, done = [], as_list(spec.get("sitemap")), set()
    while queue:
        url = queue.pop(0)
        if url in done:
            continue
        done.add(url)
        root = reader.xml(url)
        locs = [e.text.strip() for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "loc" and e.text]
        if root.tag.endswith("sitemapindex"):
            queue += [u for u in locs if any(p.fullmatch(u) for p in follow)]
        else:
            found += [u for u in locs if any(p.fullmatch(u) for p in pages) and u not in found]
    return found


def paged(template: str, first: int, one_page) -> list[str]:
    found, number = [], first
    while True:
        url = template.replace("{page}", str(number))
        try:
            here = one_page(url)
        except ReadError as error:
            if number > first and error.kind == GONE:
                break
            raise
        new = [u for u in dict.fromkeys(here) if u not in found]
        if not new:
            break
        found += new
        number += 1
        if "{page}" not in template or number - first >= MAX_PAGES:
            break
    return found


def feed_addresses(reader: Reader, spec: dict) -> list[str]:
    pages = patterns(spec.get("pages"))

    def one(url: str) -> list[str]:
        links = []
        for item in reader.xml(url).iter():
            if item.tag.rsplit("}", 1)[-1] in ("item", "entry"):
                for link in item:
                    if link.tag.rsplit("}", 1)[-1] == "link":
                        links.append((link.text or link.attrib.get("href") or "").strip())
        return [u for u in links if u and (not pages or any(p.fullmatch(u) for p in pages))]

    found = []
    for template in as_list(spec.get("feeds")):
        found += [u for u in paged(template, 1, one) if u not in found]
    return found


def links_of(html: str, base: str, shape: list[re.Pattern], within: str | None = None, cards: str | None = None,
             between: list[str] | None = None, holding: str | None = None) -> list[str]:
    tree = Tree(html)

    def anchors(root: Node):
        for node in ([root] if root.tag == "a" else []) + list(root.walk()):
            if node.tag == "a" and node.attrs.get("href"):
                whole = urldefrag(urljoin(base, node.attrs["href"].strip()))[0]
                for p in shape:
                    address = whole if re.escape("?") in p.pattern else whole.split("?", 1)[0]
                    if p.fullmatch(address):
                        head, mark, query = address.partition("?")
                        yield head + mark + quote(query, safe="=&%+;,:/?@!$'()*-._~")
                        break

    if cards:
        found = [next(iter(anchors(card)), None) for card in select(tree, cards)]
        return [u for u in found if u]
    if between:
        start, end = (next(iter(select(tree, s)), None) for s in between)
        inside, found = False, []
        for node in tree.root.walk():
            inside = inside or node is start
            if node is end:
                break
            if inside and node.tag == "a" and node.attrs.get("href"):
                found += list(anchors(node))
        return found
    roots = select(tree, within) if within else [tree.root]
    return [u for root in roots if not holding or re.search(holding, root.text()) for u in anchors(root)]


def list_addresses(reader: Reader, maker: dict, spec: dict) -> list[str]:
    shape = patterns(spec.get("pages") or maker.get("pages"))
    found = []
    for item in spec.get("lists") or []:
        own = patterns(item.get("pages")) or shape

        def one(url: str, item=item, own=own) -> list[str]:
            html = reader.browse(maker, url, item.get("wait")) if item.get("browser") else reader.text(url)[0]
            return links_of(html, url, own, item.get("within"), item.get("cards"), item.get("between"),
                            item.get("holding"))

        found += [u for u in paged(item["url"], item.get("first", 1), one) if u not in found]
    return found


def one_per_colour(maker: dict, addresses: list[str]) -> list[str]:
    spec = maker.get("colours")
    if not spec:
        return addresses
    kept, seen = [], set()
    for url in addresses:
        found = re.search(spec["of"], url)
        key = re.sub(spec["strip"], "", found.group(1)) if found else url
        if key not in seen:
            seen.add(key)
            kept.append(url)
    return kept


def listing(reader: Reader, maker: dict) -> list[str]:
    found = []
    for part in (sitemap_addresses(reader, maker) if maker.get("sitemap") else [],
                 feed_addresses(reader, maker) if maker.get("feeds") else [],
                 list_addresses(reader, maker, maker) if maker.get("lists") else []):
        found += [u for u in part if u not in found]
    if maker.get("exclude"):
        found = [u for u in found if not re.search(maker["exclude"], u)]
    return one_per_colour(maker, found)


def post_addresses(reader: Reader, maker: dict) -> list[str]:
    news = maker["news"]
    found = []
    for part in (sitemap_addresses(reader, news) if news.get("sitemap") else [],
                 feed_addresses(reader, news) if news.get("feeds") else [],
                 list_addresses(reader, maker, news) if news.get("lists") else []):
        found += [u for u in part if u not in found]
    return found


# --- a run ----------------------------------------------------------------

def sentence(error: Exception) -> str:
    return " ".join(f"{type(error).__name__}: {error}".split())


def read_product(reader: Reader, maker: dict, url: str) -> tuple[dict, str]:
    way = maker["read"]
    try:
        if way == "browser":
            html = reader.browse(maker, url)
        else:
            html = reader.text(url)[0]
        return parse_page(maker, html, url), html
    except ReadError as error:
        if way == "browser" or reader.site(url) in reader.pauses or error.kind not in (NOTHING, PARSE, CHARSET):
            raise
    html = reader.browse(maker, url)
    return parse_page(maker, html, url), html


def shop_page(reader: Reader, maker: dict, html: str, url: str) -> tuple[float | None, int | None]:
    spec = maker.get("shop")
    if not spec:
        return None, None
    tree = Tree(html)
    link = next((absolute(n.attrs["href"], url) for n in tree.root.walk()
                 if n.tag == "a" and n.attrs.get("href") and re.search(spec["link"], absolute(n.attrs["href"], url))), None)
    if not link:
        return None, None
    page = Tree(reader.text(link)[0])
    price, open_price = read_prices([_first_text(page, s) for s in spec["price"]], maker.get("currency") or "JPY")
    return price, open_price


def sony_store_price(reader: Reader, maker: dict, html: str) -> float | None:
    address = maker.get("sony_store")
    if not address:
        return None
    lead = next((n for n in Tree(html).root.walk() if n.tag == "sony-store-purchase-lead"), None)
    labels = lead.attrs.get("aem-labels", "") if lead else ""
    numbers = re.search(r'"dataProductId"\s*:\s*"(\d+(?:,\d+)*)', labels)
    if not numbers:
        return None
    group = re.search(r'"dataProductGroupId"\s*:\s*"(\w+(?:,\w+)*)', labels)
    pg_id, product_id = (found.group(1).replace(",", "%7C") if found else "" for found in (group, numbers))
    url = f"{address}?pg_id={pg_id}&product_id={product_id}&add_res=1&callback=ss_callback0"
    body = reader.text(url)[0]
    try:
        answer = json.loads(body[body.index("(") + 1:body.rindex(")")])
        status = answer["st"]
    except (ValueError, KeyError, TypeError):
        raise ReadError(PARSE, f"the Store's answer does not parse at {url}") from None
    hidden = answer.get("ph") == "1" and answer.get("yotei") == "0"
    amount = str(answer.get("price") or "").replace(",", "")
    if status in STORE_UNSHOWN or hidden or not amount.isdigit() or not int(amount):
        return None
    return float(amount)


def reading_of(entry: dict) -> str:
    part = {k: v for k, v in entry.items() if k not in ADDRESS_KEYS + OTHER_KEYS}
    part["kinds"] = list(part["kinds"].items())
    return hashlib.sha256(json.dumps(part, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def addressing_of(entry: dict) -> dict:
    return {k: entry[k] for k in ADDRESS_KEYS if k in entry}


def normal(url: str) -> str:
    return urldefrag(url)[0].split("?", 1)[0].rstrip("/")


class Run:
    def __init__(self):
        self.read = 0
        self.due = self.done = 0
        self.sites: list[tuple[str, float, int]] = []
        self.failed: dict[str, str] = {}
        self.refused: set[str] = set()
        self.unasked: dict[str, str] = {}
        self.skipped: dict[str, dict[str, int]] = {}
        self.left = {"listings": 0, "pages": 0, "posts": 0}
        self.waiting = 0

    def refuse(self, maker: str, why: str):
        self.failed[maker] = why
        self.refused.add(maker)

    def skip(self, maker: str, cause: str):
        self.skipped.setdefault(maker, {})
        self.skipped[maker][cause] = self.skipped[maker].get(cause, 0) + 1

    def leave(self, maker: str, what: str, before: str):
        if before or maker not in self.unasked:
            self.unasked[maker] = (f"{what} not asked again, as the run's time was spent: {before}" if before
                                   else f"{what} not asked, as the run's time was spent")

    def add(self, other: "Run"):
        self.read += other.read
        self.waiting += other.waiting
        self.failed.update(other.failed)
        self.refused |= other.refused
        self.unasked.update(other.unasked)
        self.skipped.update(other.skipped)
        self.sites += other.sites
        for key, value in other.left.items():
            self.left[key] += value


def cause_label(error: ReadError) -> str:
    return {REFUSED: "refused", GONE: "gone", NOTHING: "nothing found", PARSE: "data not parsed", CHARSET: "unknown character set"
            }.get(error.kind) or re.sub(r" at \S+.*", "", error.why)


def refuse(reader: Reader, makers: list[dict], run: Run, refused: dict, why: str):
    run.refuse(key_of(refused), why)
    sites = {reader.site(a) for a in addresses_of(refused)}
    for maker in makers:
        if key_of(maker) in run.refused:
            continue
        if maker["name"] == refused["name"] and sites & {reader.site(a) for a in addresses_of(maker)}:
            run.refuse(key_of(maker), why)
        elif maker.get("shopify") and reader.shopify_refused:
            run.refuse(key_of(maker), reader.shopify_refused)


def read_listings(reader: Reader, makers: list[dict], at: str, run: Run):
    with database() as conn:
        entries = {r["maker"]: r["entry"] for r in conn.execute("SELECT maker, entry FROM field_news_makers")}
        for maker in makers:
            if entries.get(key_of(maker)) is not None:
                was = json.loads(entries[key_of(maker)])
                if was["kinds"] == maker["kinds"]:
                    was["kinds"] = maker["kinds"]
                conn.execute("UPDATE field_news_products SET read_by = ? WHERE maker = ? AND read_at IS NOT NULL"
                             " AND read_by IS NULL", (reading_of(was), key_of(maker)))
    queue = [(maker, "") for maker in makers]
    while queue:
        maker, before = queue.pop(0)
        name = key_of(maker)
        if name in run.refused:
            continue
        try:
            urls = listing(reader, maker)
        except ReadError as error:
            if error.kind == TIME:
                run.left["listings"] += 1 + len(queue)
                for m, met_before in [(maker, before), *queue]:
                    run.leave(key_of(m), "listing", met_before)
                return
            if error.kind == AGAIN and not before:
                queue.append((maker, error.why))
                continue
            why = f"listing not read whole: {error.why}"
            if error.kind == REFUSED:
                refuse(reader, makers, run, maker, why)
            else:
                run.failed[name] = why
            continue
        except Exception as error:  # one maker must not take the others off the page
            run.failed[name] = f"listing not read whole: {sentence(error)}"
            continue
        if not urls:
            run.failed[name] = "listing not read whole: it gave no product address"
            continue
        entry = json.dumps(maker, ensure_ascii=False, sort_keys=True)
        first = name not in entries or (entries[name] is not None
                                        and addressing_of(json.loads(entries[name])) != addressing_of(maker))
        with database() as conn:
            conn.execute("INSERT INTO field_news_makers (maker, first_listed_at, entry) VALUES (?, ?, ?)"
                         " ON CONFLICT(maker) DO UPDATE SET entry = excluded.entry", (name, at, entry))
            conn.execute("UPDATE field_news_products SET listed = 0 WHERE maker = ?", (name,))
            for url in urls:
                conn.execute("INSERT INTO field_news_products (url, maker, found_at, earlier, listed) VALUES (?, ?, ?, ?, 1)"
                             " ON CONFLICT(url) DO UPDATE SET listed = 1", (key_of(maker, url), name, at, int(first)))


def due_pages(reader: Reader, makers: list[dict], now: datetime, run: Run) -> list[tuple[dict, str]]:
    again: dict[str, list[str]] = {}
    new: dict[str, list[str]] = {}
    with database() as conn:
        rows = conn.execute("SELECT url, maker, read_at, read_by FROM field_news_products WHERE listed = 1"
                            " ORDER BY read_at, found_at, url").fetchall()
    configured = {key_of(m): m for m in makers}
    for r in rows:
        maker = configured.get(r["maker"])
        if maker is not None and (r["read_at"] is None or now - datetime.fromisoformat(r["read_at"]) >= REREAD
                                  or r["read_by"] not in (None, reading_of(maker))):
            run.due += 1
            if r["maker"] not in run.refused:
                (new if r["read_at"] is None else again).setdefault(r["maker"], []).append(address_of(maker, r["url"]))
    order, taken = [], {}
    for due in (again, new):
        turns = []
        while any(due.values()):
            turns += [(maker, due[key_of(maker)].pop(0)) for maker in makers if due.get(key_of(maker))]
        for maker, url in fields_in_turn(reader, turns):
            site = reader.site(url)
            if taken.get(site, 0) < CAP:
                taken[site] = taken.get(site, 0) + 1
                order.append((maker, url))
            else:
                run.waiting += 1
    return order


def fields_in_turn(reader: Reader, pages: list[tuple[dict, str]]) -> list[tuple[dict, str]]:
    by_site: dict[str, dict[str, list]] = {}
    for maker, url in pages:
        by_site.setdefault(reader.site(url), {}).setdefault(field_of(maker), []).append((maker, url))
    mixed = {}
    for site, fields in by_site.items():
        turns = []
        while any(fields.values()):
            turns += [queue.pop(0) for queue in fields.values() if queue]
        mixed[site] = iter(turns)
    return [next(mixed[reader.site(url)]) for _, url in pages]


def store_read(url: str, at: str, by: str, seen: dict, shop: tuple[float | None, int | None] = (None, None)):
    with database() as conn:
        conn.execute("UPDATE field_news_products SET read_at = :at, read_by = :by, name = :name, picture = :picture, kind = :kind,"
                     " price = :price, open_price = :open_price, currency = :currency, ended = :ended, released = :released,"
                     " shop_price = :shop_price, shop_open = :shop_open WHERE url = :url",
                     dict(seen, at=at, by=by, url=url, shop_price=shop[0], shop_open=shop[1]))


def store_gone(url: str, at: str, by: str):
    with database() as conn:
        conn.execute("UPDATE field_news_products SET read_at = ?, read_by = ? WHERE url = ?", (at, by, url))


def read_products(reader: Reader, makers: list[dict], order: list[tuple[dict, str]], at: str, run: Run):
    queue = [(m, u, "") for m, u in order]
    while queue:
        maker, url, before = queue.pop(0)
        name = key_of(maker)
        if name in run.refused:
            run.waiting += 1
            continue
        part = ""
        try:
            seen, html = read_product(reader, maker, url)
            shop = (None, None)
            if maker.get("shop"):
                part = "shop page: "
                try:
                    shop = shop_page(reader, maker, html, url)
                except ReadError as error:
                    if error.kind != GONE:
                        raise
                    run.skip(name, part + "gone")
            if maker.get("sony_store"):
                part = "Sony Store: "
                try:
                    amount = sony_store_price(reader, maker, html)
                    if amount is not None:
                        seen.update(price=amount, open_price=0)
                except ReadError as error:
                    if error.kind != GONE:
                        raise
                    run.skip(name, part + "gone")
        except ReadError as error:
            if error.kind == TIME:
                run.left["pages"] += 1 + len(queue)
                for m, _, met_before in [(maker, url, before), *queue]:
                    run.leave(key_of(m), "product pages", met_before)
                return
            if error.kind == REFUSED:
                refuse(reader, makers, run, maker, part + error.why)
                run.skip(name, part + cause_label(error))
            elif error.kind == GONE:
                store_gone(key_of(maker, url), at, reading_of(maker))
                run.done += 1
                run.skip(name, "gone")
            elif error.kind == AGAIN and not before:
                queue.append((maker, url, part + error.why))
            else:
                run.skip(name, part + cause_label(error))
            continue
        except Exception as error:
            run.skip(name, f"unexpected {type(error).__name__}")
            continue
        if maker.get("skip") and re.search(maker["skip"], seen["name"]):
            seen["kind"] = None
        store_read(key_of(maker, url), at, reading_of(maker), seen, shop)
        run.read += 1
        run.done += 1


def read_posts(reader: Reader, makers: list[dict], at: str, run: Run):
    queues: dict[str, list[tuple[str, bool]]] = {}
    pending = [(maker, False) for maker in makers if maker.get("news")]
    while pending:
        maker, again = pending.pop(0)
        name = key_of(maker)
        if name in run.refused:
            continue
        try:
            posts = post_addresses(reader, maker)
        except ReadError as error:
            if error.kind == TIME:
                run.left["posts"] += 1 + len(pending)
                return
            if error.kind == AGAIN and not again:
                pending.append((maker, True))
            elif error.kind == REFUSED:
                refuse(reader, makers, run, maker, f"news listing: {error.why}")
                run.skip(name, f"news listing: {cause_label(error)}")
            else:
                run.skip(name, f"news listing: {cause_label(error)}")
            continue
        with database() as conn:
            known = {address_of(maker, r["url"])
                     for r in conn.execute("SELECT url FROM field_news_posts WHERE maker = ?", (name,))}
        queues[name] = [(u, False) for u in posts if u not in known][:NEWS_CAP]
    by_name = {key_of(m): m for m in makers}
    while any(queues.values()):
        for name in list(queues):
            if not queues[name]:
                continue
            if name in run.refused:
                queues[name] = []
                continue
            url, again = queues[name].pop(0)
            try:
                html = reader.text(url)[0]
            except ReadError as error:
                if error.kind == TIME:
                    run.left["posts"] += 1 + sum(len(q) for q in queues.values())
                    return
                if error.kind == REFUSED:
                    refuse(reader, makers, run, by_name[name], f"news post: {error.why}")
                    run.skip(name, f"news post: {cause_label(error)}")
                    continue
                if error.kind == AGAIN and not again:
                    queues[name].append((url, True))
                    continue
                if error.kind != GONE:
                    run.skip(name, f"news post: {cause_label(error)}")
                    continue
                html = ""
            store_post(by_name[name], url, html, at)


def store_post(maker: dict, url: str, html: str, at: str):
    name = key_of(maker)
    with database() as conn:
        products = {normal(address_of(maker, r["url"])): r["url"] for r in conn.execute(
            "SELECT url FROM field_news_products WHERE maker = ? AND listed = 1", (name,))}
    tree = Tree(html)
    body = select(tree, maker["news"].get("body", "body"))
    text = " ".join(n.text() for n in body[:1])
    alias = maker["news"].get("alias")
    named = (normal(re.sub(alias[0], alias[1], absolute(n.attrs["href"], url)) if alias else absolute(n.attrs["href"], url))
             for n in (body[0] if body else tree.root).walk() if n.tag == "a" and n.attrs.get("href"))
    linked = {products[address] for address in named if address in products}
    product = next(iter(linked)) if len(linked) == 1 else None
    price, open_price = read_prices([text], maker.get("currency") or "JPY")
    with database() as conn:
        conn.execute("INSERT OR REPLACE INTO field_news_posts (url, maker, read_at, product, price, open_price, released)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (key_of(maker, url), name, at, product, price, open_price, release_of(text)))


def site_groups(reader: Reader, makers: list[dict]) -> list[list[dict]]:
    groups: list[tuple[set[str], list[int]]] = []
    for index, maker in enumerate(makers):
        sites, members = {reader.site(a) for a in addresses_of(maker)}, [index]
        for group in [g for g in groups if g[0] & sites]:
            groups.remove(group)
            sites |= group[0]
            members += group[1]
        groups.append((sites, members))
    return [[makers[i] for i in sorted(members)] for _, members in sorted(groups, key=lambda g: min(g[1]))]


def site_label(reader: Reader, makers: list[dict]) -> str:
    hosts = list(dict.fromkeys(host_of(a) for m in makers for a in addresses_of(m)))
    shops = [h for h in hosts if h in reader.shopify]
    others = [h for h in hosts if h not in reader.shopify]
    return ", ".join(others + ([f"{SHOPIFY} ({', '.join(shops)})"] if shops else []))


def read_site(reader: Reader, makers: list[dict], now: datetime, run: Run):
    started, at = time.monotonic(), now.isoformat()
    try:
        read_listings(reader, makers, at, run)
        read_products(reader, makers, due_pages(reader, makers, now, run), at, run)
        read_posts(reader, makers, at, run)
    except Exception as error:
        for maker in makers:
            run.failed.setdefault(key_of(maker), f"site not read to its end: {sentence(error)}")
    run.sites.append((site_label(reader, makers), time.monotonic() - started, run.due - run.done))


def update(makers: list[dict], now: datetime) -> Run:
    reader, run = Reader(makers), Run()
    groups = [(group, Run()) for group in site_groups(reader, makers)]
    threads = [threading.Thread(target=read_site, args=(reader, group, now, part), daemon=True) for group, part in groups]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        reader.close()
    for _, part in groups:
        run.add(part)
    run.waiting += run.left["pages"]
    return run


def rates(currencies: set[str], at: str = "") -> dict[str, float]:
    found = {"JPY": 1.0}
    for currency in sorted(currencies - {"JPY"}):
        try:
            body = download(RATES.format(currency))[0]
            found[currency] = float(json.loads(body)[0]["rate"])
            with store.connect() as conn:
                conn.execute("INSERT OR REPLACE INTO field_news_rates (currency, rate, read_at) VALUES (?, ?, ?)",
                             (currency, found[currency], at))
        except (ReadError, ValueError, KeyError, IndexError, TypeError):
            with store.connect() as conn:
                stored = conn.execute("SELECT rate FROM field_news_rates WHERE currency = ?", (currency,)).fetchone()
            if stored:
                found[currency] = stored["rate"]
    return found


def priced(row, posts: list) -> tuple[float | None, str]:
    amounts = [a for a in (row["price"], row["shop_price"], *[p["price"] for p in posts]) if a is not None]
    if amounts:
        return min(amounts), ""
    said_open = (row["open_price"] is None or row["open_price"] == 1 or row["shop_open"] == 1
                 or any(p["open_price"] == 1 for p in posts))
    return None, "オープン価格" if said_open else "価格表示なし"


def shown(makers: list[dict], at: str = "", yen: dict[str, float] | None = None) -> list[dict]:
    """The products the page lists, months newest first, これまでの製品 last; newest first within a month."""
    by_key = {key_of(m): m for m in makers}
    names = list(by_key)
    with store.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM field_news_products WHERE listed = 1 AND read_at IS NOT NULL AND kind IS NOT NULL"
            f" AND ended = 0 AND name != '' AND maker IN ({','.join('?' * len(names))})", names).fetchall()
        posts: dict[str, list] = {}
        for p in conn.execute("SELECT * FROM field_news_posts WHERE product IS NOT NULL"):
            posts.setdefault(p["product"], []).append(p)
    yen = {} if yen is None else yen
    yen.update(rates({r["currency"] for r in rows if r["price"] is not None or r["shop_price"] is not None
                      or any(p["price"] is not None for p in posts.get(r["url"], []))} - set(yen), at))
    products = []
    for r in rows:
        mine = posts.get(r["url"], [])
        amount, missing = priced(r, mine)
        released = r["released"] or min((p["released"] for p in mine if p["released"]), default=None)
        day = released or datetime.fromisoformat(r["found_at"]).astimezone(JST).date().isoformat()
        month = EARLIER if not released and r["earlier"] else f"{day[:4]}.{day[5:7]}"
        currency, rate = r["currency"], yen.get(r["currency"])
        if amount is None:
            price = missing
        else:
            shown_amount = f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.2f}"
            price = SIGNS[currency] + shown_amount if currency in SIGNS else f"{currency} {shown_amount}"
        maker = by_key[r["maker"]]
        products.append({"brand": maker["name"], "name": r["name"], "kind": r["kind"], "currency": currency, "price": price,
                         "jpy": None if amount is None or rate is None else round(amount * rate), "month": month, "day": day,
                         "url": address_of(maker, r["url"]), "src": r["picture"]})
    products.sort(key=lambda p: (p["month"] != EARLIER, p["month"], p["day"], p["name"]), reverse=True)
    return products


def summary(makers: list[dict], run: Run, products: list[dict]) -> str:
    listed = {key_of(m): 0 for m in makers}
    for p in products:
        listed[p.get("by", p["brand"])] = listed.get(p.get("by", p["brand"]), 0) + 1
    lines = ["### field-news",
             f"{run.read} product pages read; {run.waiting} due pages wait for a later run; "
             f"{len(products)} products of {len({p['brand'] for p in products})} makers on the page."]
    left = {k: v for k, v in run.left.items() if v}
    if left:
        lines.append("left for time: " + ", ".join(f"{v} {k}" for k, v in left.items()))
    for maker in makers:
        name = key_of(maker)
        skipped = run.skipped.get(name, {})
        why = "; ".join(f"{n} {cause}" for cause, n in sorted(skipped.items()))
        lines.append(f"- {label_of(maker)}: {listed[name]} on the page" + (f"; skipped {sum(skipped.values())} ({why})" if skipped else "")
                     + (f"; NOT ASKED AGAIN THIS RUN: {run.failed[name]}" if name in run.refused
                        else f"; {run.failed[name]}" if name in run.failed else ""))
    lines += ["", "sites, read side by side:"]
    lines += [f"- site {label}: {seconds:.0f} s, {left} due pages left" for label, seconds, left in run.sites]
    return "\n".join(lines) + "\n"


def met(run: Run, name: str) -> str:
    found = [run.failed[name]] if name in run.failed else []
    if name in run.skipped:
        found.append("skipped " + ", ".join(f"{n} {cause}" for cause, n in sorted(run.skipped[name].items())))
    if name in run.unasked:
        found.append(run.unasked[name])
    return "; ".join(found) or "no request failed in this run"


def stayed_empty(makers: list[dict], run: Run, having: set[str], now: datetime) -> list[str]:
    empty = {key_of(m): m for m in makers if key_of(m) not in having}
    with database() as conn:
        since = {r["maker"]: r["since"] for r in conn.execute("SELECT maker, since FROM field_news_empty")}
        conn.executemany("DELETE FROM field_news_empty WHERE maker = ?", [(name,) for name in since if name not in empty])
        conn.executemany("INSERT INTO field_news_empty (maker, since) VALUES (?, ?)",
                         [(name, now.isoformat()) for name in empty if name not in since])
    return [f"{label_of(maker)}: since {datetime.fromisoformat(since[name]).astimezone(JST):%Y-%m-%d %H:%M} JST; {met(run, name)}"
            for name, maker in empty.items() if name in since and now - datetime.fromisoformat(since[name]) >= EMPTY_AFTER]


def annotation_text(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def page_of(field: dict, fields: list[dict], products: list[dict]) -> str:
    links = f'<h2 aria-current="page">{escape(field["title"])}</h2>' + "".join(
        f'<a href="{escape(other["page"])}">{escape(other["title"])}</a>' for other in fields if other is not field)
    html = TEMPLATE.read_text(encoding="utf-8")
    # "<" is escaped so that no maker's text can end the script element
    for mark, value in (("<!--TITLE-->", escape(field["title"])), ("<!--EYEBROW-->", escape(field["eyebrow"])),
                        ("<!--FIELDS-->", links), ("<!--LEAD-->", escape(field["lead"])),
                        ("/*KINDS*/{}", json.dumps(field["kinds"], ensure_ascii=False).replace("<", "\\u003c")),
                        ("/*DATA*/[]", json.dumps(products, ensure_ascii=False).replace("<", "\\u003c"))):
        html = html.replace(mark, value)
    return html


def run(out: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    fields = field_settings()
    listed = [[Maker(entry, field["id"]) for entry in field_file(field)["makers"]] for field in fields]
    makers = [maker for own in listed for maker in own]
    done = update(makers, now)
    yen: dict[str, float] = {}
    pages = [shown(own, now.isoformat(), yen) for own in listed]
    products = [dict(p, by=stored(field["id"], p["brand"])) for field, page in zip(fields, pages) for p in page]
    report = summary(makers, done, products)
    print(report, end="")
    for maker in makers:
        if key_of(maker) in done.failed:
            print(f"::warning title=field-news maker not read whole::{label_of(maker)}: {done.failed[key_of(maker)]}")
    empty = stayed_empty(makers, done, {p["by"] for p in products}, now)
    if empty:
        print("::error title=field-news makers with nothing on the page for 3 days or more::" + annotation_text("\n".join(empty)))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(report)
    if not products:
        # an empty page would replace the one already deployed
        print("::error title=field-news::no product to list; nothing was written")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    for field, page in zip(fields, pages):
        (out / field["page"]).write_text(page_of(field, fields, page), encoding="utf-8")
    return 0
