"""Bounded first-party headline discovery for engineering newsrooms."""
from functools import lru_cache
from html import unescape
from html.parser import HTMLParser
import json
import re
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError

# The official listing is the trust root. Never follow feeds we didn't verify
# or browse links beyond the listing's own publisher and one article hop.
EXCLUDE = re.compile(r"/(?:tag|tags|category|categories|author|careers|jobs|events|webinar|team|contact|privacy|rss|search)(?:/|$)|\.(?:pdf|zip|jpe?g|png|svg|mp4)$", re.I)
SIGNAL = re.compile(r"(?:^|/)(?:news(?:room|room-releases)?|press(?:-release[s]?)?|blog|articles|stories|post[s]?|insights|resources|updates|announcement[s]?|news-releases|\d{4})(?:/|-)", re.I)
ANNOUNCEMENT = re.compile(r"(?:^|/)(?:news(?:room)?|news-releases|press(?:-release[s]?)?|updates|announcement[s]?|company|research-and-news)(?:/|-)", re.I)
ATTR_DATE = re.compile(r"(?:posted|publish|created|entry|article|post|press|story|blog|news|release|byline|field|hero).*date|^date$", re.I)


class Page(HTMLParser):
    def __init__(self, s):
        super().__init__(convert_charrefs=True)
        self.links, self.meta, self.structured, self.dates = [], {}, [], []
        self.which = None
        self.title = ""
        self.published_comment = None
        self.feed(s)

    def handle_starttag(self, tag, attributes):
        a = dict(attributes)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "meta":
            key = a.get("property") or a.get("name") or a.get("itemprop")
            if key and a.get("content"):
                self.meta[key.casefold()] = a["content"]
        elif tag == "script" and a.get("type") == "application/ld+json":
            self.which = ("json", tag, [])
        elif tag == "time" and a.get("datetime"):
            if a.get("itemprop", "").casefold() != "datemodified":
                self.dates.append(a["datetime"])
        elif tag in ("p", "span", "div", "h2", "time") and (ATTR_DATE.search(a.get("class") or "") or a.get("itemprop") == "datePublished"):
            self.which = ("date", tag, [])
        elif tag == "title":
            self.which = ("title", tag, [])

    def handle_comment(self, value):
        m = re.fullmatch(r"\s*Published (.+? UTC)\s*", value, re.I)
        if m:
            self.published_comment = m[1]

    def handle_data(self, value):
        if self.which:
            self.which[2].append(value)

    def handle_endtag(self, tag):
        if not self.which or self.which[1] != tag:
            return
        kind, _, pieces = self.which
        self.which = None
        value = "".join(pieces).strip()
        if kind == "date":
            self.dates.append(value)
        elif kind == "title":
            self.title = value
        else:
            try:
                self.structured.append(json.loads(value))
            except ValueError:
                pass


def _article_nodes(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from _article_nodes(x)
    elif isinstance(obj, dict):
        ty = obj.get("@type") or ""
        if obj.get("datePublished") and re.search(r"Article|Posting|Report|News", str(ty), re.I):
            yield obj
        for k in ("@graph", "mainEntity", "itemListElement", "item"):
            yield from _article_nodes(obj.get(k))


def candidates(root, links, clean, announcements=False, extra_path=None):
    host = urlsplit(root).hostname.removeprefix("www.")
    home = urlsplit(root).path.rstrip("/")
    result = {}
    for value in links:
        url = clean(value, root)
        if not url:
            continue
        p = urlsplit(url)
        if p.hostname.removeprefix("www.") != host:
            continue
        path = p.path.rstrip("/")
        if len(path) < 9 or path == home or EXCLUDE.search(path):
            continue
        # A section home can itself have a year or slug; require an article-like
        # last component or a specifically documented section prefix.
        tail = path.split("/")[-1]
        if not (("-" in tail and len(tail) >= 10) or (extra_path and path.startswith(extra_path))):
            continue
        allowed = ANNOUNCEMENT if announcements else SIGNAL
        if not (allowed.search(path) or (extra_path and path.startswith(extra_path))):
            continue
        prefix = bool(home and path.startswith(home + "/"))
        result.setdefault(url, prefix)
    return sorted(result, key=lambda u: not result[u])


def scan(root, clean, read, entry, date, announcements=False, extra_path=None):
    @lru_cache
    def rules(origin):
        robot = RobotFileParser()
        try:
            text = read(origin + "/robots.txt").decode("utf-8", "replace")
        except HTTPError as e:
            if e.code not in (404, 410):
                raise
            text = ""
        robot.parse(text.splitlines())
        return robot

    def get(url):
        p = urlsplit(url)
        if not rules(f"{p.scheme}://{p.netloc}").can_fetch("JEV-Radar", url):
            raise ValueError("Restricted by robots.txt")
        raw, final = read(url, final_url=True)
        rawpage = Page(raw.decode("utf-8", "replace"))
        return rawpage, final

    listing, final = get(root)
    links = candidates(final, listing.links, clean, announcements, extra_path)
    seen, errors = [], 0
    for node in _article_nodes(listing.structured):
        headline, url = node.get("headline") or node.get("name"), node.get("url")
        if url and candidates(final, [url], clean, announcements, extra_path):
            item = entry(headline, url, date(node.get("datePublished")), final)
            if item:
                seen.append(item)

    if not links and not seen:
        raise ValueError("No verified article links in official listing")
    already = {x["url"] for x in seen}
    for url in [u for u in links if u not in already][:7]:
        try:
            page, final_article = get(url)
            p = page.meta
            obj = next(_article_nodes(page.structured), {})
            value = (obj.get("datePublished") or p.get("article:published_time")
                     or p.get("datepublished") or p.get("pubdate") or p.get("date") or page.published_comment)
            # Never use lastmod, updated, crawl date, or file modification time.
            stamp = date(value) if value else None
            if not stamp:
                stamp = next((d for raw in page.dates if (d := date(raw))), None)
            headline = obj.get("headline") or p.get("og:title") or page.title
            item = entry(headline, final_article, stamp, final)
            if item:
                seen.append(item)
            else:
                errors += 1
        except (OSError, ValueError, TypeError):
            errors += 1
    if errors and not seen:
        raise ValueError("No publication dates verified")
    return seen, bool(errors)
