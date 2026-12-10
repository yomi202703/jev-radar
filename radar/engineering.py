"""Independent, source-only engineering radar. Never calls Jev."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape, unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET

from .paths import CONFIG, STATE

GROUPS = {"formal": "形式検証", "language": "言語・コンパイラ", "database": "分散システム・DB"}
JST = timezone(timedelta(hours=9))
LIMIT = 8 * 1024 * 1024
RECHECK = timedelta(hours=4)
ROSTER = CONFIG / "engineering_sources.json"
HOSTS = {"github.com", "api.github.com", "lean-lang.org", "leanprover-community.github.io",
         "quint.sh", "galois.com", "www.galois.com", "formal.land", "blog.llvm.org",
         "blog.rust-lang.org", "ziglang.org", "tigerbeetle.com", "duckdb.org", "clickhouse.com"}
UNSTABLE = re.compile(r"(?:nightly|snapshot|(?:^|[.\-_])(?:rc|alpha|beta|preview|dev)(?:[.\-_\d]|$))", re.I)
HIRING = re.compile(r"\b(?:job openings?|we(?:’|')re hiring|now hiring|join our team|job postings?)\b", re.I)


def date(text):
    if not text:
        return None
    for parser in (datetime.fromisoformat, parsedate_to_datetime,
                   lambda value: datetime.strptime(value, "%B %d, %Y")):
        try:
            dt = parser(text.strip())
            return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            continue
    return None


def official_url(value, origin):
    try:
        p = urlsplit(urljoin(origin, value))
        if p.scheme != "https" or p.hostname not in HOSTS or p.username or p.password or p.port:
            return None
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except (ValueError, TypeError):
        return None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(url, github=False):
    headers = {"User-Agent": "JEV-Radar/1.0 (official engineering news)"}
    if github:
        if urlsplit(url).hostname != "api.github.com":
            raise ValueError("Unexpected GitHub API host")
        headers["Accept"] = "application/vnd.github+json"
        if os.getenv("GH_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    opener = build_opener(_NoRedirect()).open if github else urlopen
    with opener(Request(url, headers=headers), timeout=8) as resp:
        if not official_url(resp.geturl(), url):
            raise ValueError("Unexpected source redirect")
        data = resp.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Response too large")
        return data


def entry(title, url, stamp, origin):
    link = official_url(url, origin) if url else None
    clean = " ".join(str(title or "").split())[:300]
    if link and clean and stamp and not HIRING.search(clean) and not re.search(r"/(?:careers|jobs)(?:/|$)", link):
        return {"title": clean, "url": link, "date": stamp.isoformat()}
    return None


def releases(repo):
    url = f"https://api.github.com/repos/{repo}/releases"
    raw = json.loads(read(url + "?per_page=30", github=True))
    if not isinstance(raw, list):
        raise ValueError("Expected GitHub release list")
    items = []
    for row in raw:
        tag = row.get("tag_name") or ""
        if not tag or row.get("draft") or row.get("prerelease") or UNSTABLE.search(tag):
            continue
        if repo.casefold() == "clickhouse/clickhouse" and not tag.endswith(("-stable", "-lts")):
            continue
        link = row.get("html_url") or ""
        p = urlsplit(link)
        if p.hostname != "github.com" or not p.path.lower().startswith(f"/{repo.lower()}/releases/tag/"):
            continue
        item = entry(row.get("name") or tag, link, date(row.get("published_at")), url)
        if item:
            items.append(item)
    return items


def feed(url):
    root = ET.fromstring(read(url))
    def text(node, *keys):
        for key in keys:
            leaf = node.find("{*}" + key)
            if leaf is not None and leaf.text:
                return leaf.text
        return ""
    rows = root.findall(".//{*}entry") if root.tag.endswith("feed") else root.findall(".//{*}item")
    if not rows:
        raise ValueError("Feed provides no entries")
    items = []
    for row in rows[:50]:
        link = text(row, "link")
        for a in row.findall("{*}link"):
            if a.get("rel", "alternate") == "alternate" and a.get("href"):
                link = a.get("href")
                break
        # Atom often offers only updated; don't mistake edits for publication
        # when a published date is available.
        item = entry(text(row, "title"), link, date(text(row, "published", "pubDate", "date", "updated")), url)
        if item:
            items.append(item)
    if not items:
        raise ValueError("Feed had no usable dated links")
    return items


def galois(url, since):
    html = read(url).decode("utf-8")
    paths = list(dict.fromkeys(re.findall(r'href="(/articles/[a-z0-9-]+)"', html)))[:10]
    if not paths:
        raise ValueError("No article links in official index")
    items, failures = [], 0
    for path in paths:
        try:
            page = read(urljoin(url, path)).decode("utf-8")
            when = re.search(r'class="blog-created-date"[^>]*>([^<]+)', page)
            heading = re.search(r'<h1\b[^>]*>(.*?)</h1>', page, re.S | re.I)
            if when is None or heading is None:
                failures += 1
                continue
            dt = date(unescape(when[1]))
            if not dt:
                failures += 1
                continue
            item = entry(unescape(re.sub(r"<[^>]+>", "", heading[1])), path, dt, url)
            if dt >= since and item:
                items.append(item)
        except (ValueError, OSError):
            failures += 1
    if failures == len(paths):
        raise ValueError("Article publication dates unavailable")
    return items, failures > 0


def load(cache):
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def sources():
    return json.loads(ROSTER.read_text(encoding="utf-8"))


def refresh(cache=None, now=None, force=False):
    cache = cache or STATE / "engineering.json"
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=30)
    previous = load(cache)
    projects = sources()
    def scan(project):
        name = project["name"]
        prior = previous.get(name, {})
        result = {}
        for field in ("repo", "feed", "blog", "roadmap"):
            target = project.get(field)
            if not target:
                continue
            old = prior.get(field, {})
            last = date(old.get("checked"))
            if last and now - last < RECHECK and not force:
                result[field] = old
                continue
            state = {"checked": now.isoformat(), "status": "ok", "items": old.get("items", [])}
            if old.get("reference"):
                state["reference"] = old["reference"]
            try:
                if field == "roadmap":
                    doc = read(target).decode("utf-8")
                    paths = re.findall(r'href="(/fro/roadmap/y(\d+)(?:-(\d+))?)/?"', doc)
                    if not paths:
                        raise ValueError("No roadmap links found")
                    path, _, _ = max(paths, key=lambda p: (int(p[1]), int(p[2] or 0)))
                    state["reference"] = urljoin(target, path + "/")
                    rows = []
                elif field == "repo":
                    rows = releases(target)
                elif field == "feed":
                    rows = feed(target)
                else:
                    rows, partial = galois(target, since)
                    if partial:
                        state["status"] = "partial"
                state["items"] = merge(rows, state["items"], since, now)
            except (OSError, ValueError, ET.ParseError, TypeError):
                state["status"] = "error"
                state["items"] = merge([], state["items"], since, now)
            result[field] = state
        return name, result
    with ThreadPoolExecutor(max_workers=8) as pool:
        current = dict(pool.map(scan, projects))
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent, delete=False) as tmp:
        json.dump(current, tmp, ensure_ascii=False)
    os.replace(tmp.name, cache)
    return current


def merge(fresh, old, since, now):
    items = {}
    for item in [*fresh, *old]:
        dt = date(item.get("date"))
        if dt and since <= dt <= now:
            items.setdefault(item["url"], item)
    return sorted(items.values(), key=lambda row: row["date"], reverse=True)[:60]


def render(page, footer, cache=None, now=None):
    current = load(cache or STATE / "engineering.json")
    now = now or datetime.now(timezone.utc)
    nav = " · ".join(f'<a href="#{key}">{label}</a>' for key, label in GROUPS.items())
    parts = [f'<nav><a href="index.html">← AIニュース</a></nav><h1>技術レーダー</h1>'
             '<p>公式の安定版リリース・技術記事。直近30日、日本時間。</p>'
             f'<nav aria-label="分野">{nav}</nav>']
    roster = sources()
    kinds = {"repo": "GitHub Releases", "feed": "公式フィード", "blog": "公式ブログ", "roadmap": "公式ロードマップ"}
    statuses = {"ok": "取得済み", "partial": "一部取得", "error": "取得失敗"}
    for group, label in GROUPS.items():
        parts.append(f'<section id="{group}"><h2>{label}</h2>')
        for project in roster:
            if project["group"] != group:
                continue
            name = project["name"]
            state = current.get(name, {})
            links, rows = [], []
            for field, kind in kinds.items():
                target = project.get(field)
                if not target:
                    continue
                sub = state.get(field, {})
                url = (f"https://github.com/{target}/releases" if field == "repo" else target)
                ref = sub.get("reference")
                url = official_url(ref or url, url)
                status = statuses.get(sub.get("status"), "未取得")
                if url:
                    links.append(f'<a href="{escape(url)}">{kind}</a>（{status}）')
                rows.extend(sub.get("items", []))
            items = merge(rows, [], now - timedelta(days=30), now)
            parts.append(f'<section><h3>{escape(name)}</h3><p class="meta">{" · ".join(links)}</p>')
            if items:
                parts.append('<ul class="articles">')
                for item in items:
                    url = official_url(item["url"], "")
                    if url:
                        day = date(item["date"]).astimezone(JST).date()
                        parts.append(f'<li><time datetime="{day}">{day}</time> · '
                                     f'<a href="{escape(url)}">{escape(item["title"])}</a></li>')
                parts.append("</ul>")
            else:
                note = ("一部の取得結果を確認できていません。"
                        if any(s.get("status") != "ok" for s in state.values()) or not state
                        else "直近30日の掲載なし。")
                parts.append(f'<p class="meta">{note}</p>')
            parts.append("</section>")
        parts.append("</section>")
    return page("技術レーダー", "\n".join(parts), footer)
