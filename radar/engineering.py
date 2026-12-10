"""Independent, source-only engineering radar. Never calls Jev."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape, unescape
from html.entities import name2codepoint
from pathlib import Path
from functools import lru_cache
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET

from . import engineering_news
from .paths import CONFIG, STATE
from .source_policy import is_github_release_url

GROUPS = {
    "formal": "形式検証", "language": "言語・コンパイラ", "optimization": "自動推論・数理最適化",
    "database": "分散システム・DB", "os": "OS・仮想化", "zk": "暗号・ZKP",
    "security": "セキュリティ研究", "chips": "半導体・EDA", "scientific": "科学技術計算",
    "quantum": "量子計算", "biology": "計算生物学", "fusion": "核融合", "space": "宇宙技術",
}
JST = timezone(timedelta(hours=9))
LIMIT = 8 * 1024 * 1024
RECHECK = timedelta(hours=4)
ROSTER = CONFIG / "engineering_sources.json"
HOSTS = {"github.com", "api.github.com", "lean-lang.org", "leanprover-community.github.io",
         "quint.sh", "galois.com", "www.galois.com", "formal.land", "blog.llvm.org",
         "blog.rust-lang.org", "ziglang.org", "tigerbeetle.com", "duckdb.org", "clickhouse.com"}
@lru_cache(maxsize=1)
def permitted_hosts():
    hosts = set(HOSTS)
    for project in sources():
        for key in ("news", "feed", "blog", "roadmap", "reference"):
            if project.get(key):
                h = urlsplit(project[key]).hostname
                if h:
                    hosts.update((h, h.removeprefix("www."), "www." + h.removeprefix("www.")))
        hosts.update(project.get("official_hosts", []))
    return hosts


UNSTABLE = re.compile(r"(?:nightly|snapshot|(?:^|[.\-_])(?:rc|alpha|beta|preview|dev)(?:[.\-_\d]|$))", re.I)
PUBLIC_UPDATE = re.compile(
    r"\b(?:announc\w*|partner\w*|collaborat\w*|agreement|funding|financ\w*|investment|"
    r"earnings|results|appoint\w*|board|acqui\w*|launches|launch contract|opens|award\w*|"
    r"construct\w*|facility|facilities|expan\w*|milestone|joins|releases? version)\b", re.I)
HIRING = re.compile(r"\b(?:job openings?|we(?:’|')re hiring|now hiring|join our team|job postings?)\b", re.I)


def date(text):
    if not isinstance(text, str) or not text.strip():
        return None
    text = re.sub(r"(\d)(?:st|nd|rd|th)(?=,)", r"\1", " ".join(text.split()))
    for parser in (datetime.fromisoformat, parsedate_to_datetime,
                   lambda value: datetime.strptime(value, "%b %d, %Y, %I:%M %p UTC"),
                   lambda value: datetime.strptime(value, "%B %d, %Y"),
                   lambda value: datetime.strptime(value, "%b %d, %Y"),
                   lambda value: datetime.strptime(value, "%d %B %Y")):
        try:
            dt = parser(text.strip())
            return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            continue
    return None


def official_url(value, origin):
    try:
        p = urlsplit(urljoin(origin, value))
        if p.scheme != "https" or p.hostname not in permitted_hosts() or p.username or p.password or p.port:
            return None
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except (ValueError, TypeError):
        return None


class _OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official_url(newurl, req.full_url):
            raise ValueError("Unapproved source redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(url, github=False, final_url=False):
    headers = {"User-Agent": "JEV-Radar/1.0 (official engineering news)"}
    if github:
        if urlsplit(url).hostname != "api.github.com":
            raise ValueError("Unexpected GitHub API host")
        headers["Accept"] = "application/vnd.github+json"
        if os.getenv("GH_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    opener = build_opener(_NoRedirect() if github else _OfficialRedirect()).open
    if not official_url(url, url):
        raise ValueError("Unapproved source host")
    with opener(Request(url, headers=headers), timeout=7) as resp:
        if not official_url(resp.geturl(), url):
            raise ValueError("Unexpected source redirect")
        data = resp.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Response too large")
        return (data, resp.geturl()) if final_url else data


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
    body = read(url)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        def named_entity(match):
            name = match[1].decode("ascii")
            code = name2codepoint.get(name)
            if name in {"amp", "lt", "gt", "quot", "apos"} or not code:
                return match[0]
            return f"&#{code};".encode()
        root = ET.fromstring(re.sub(rb"&([A-Za-z][A-Za-z0-9]{1,30});", named_entity, body))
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
    scan_fields = ("feed", "blog", "roadmap", "news")
    active = [p for p in projects if any(p.get(k) and not is_github_release_url(p[k])
                                        for k in scan_fields)]
    def pending(project):
        prior = previous.get(project["name"], {})
        return min((date(prior.get(key, {}).get("checked")) or datetime.min.replace(tzinfo=timezone.utc)
                    for key in scan_fields if project.get(key) and not is_github_release_url(project[key])),
                   default=now)
    # Bound traffic per production deploy and favor sources least recently seen.
    batch = sorted(active, key=pending)[:32] if not force else active
    def scan(project):
        name = project["name"]
        prior = previous.get(name, {})
        result = {}
        for field in scan_fields:
            target = project.get(field)
            if not target or is_github_release_url(target):
                continue
            old = prior.get(field, {})
            last = date(old.get("checked"))
            if last and now - last < (timedelta(hours=8) if field == "news" else RECHECK) and not force:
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
                elif field == "feed":
                    rows = feed(target)
                elif field == "news":
                    rows, partial = engineering_news.scan(
                        target, official_url, read, entry, date,
                        project.get("public_announcements", False), project.get("article_prefix"))
                    if partial:
                        state["status"] = "partial"
                else:
                    rows, partial = galois(target, since)
                    if partial:
                        state["status"] = "partial"
                if project.get("announcement_titles_only"):
                    rows = [row for row in rows if PUBLIC_UPDATE.search(row["title"])]
                state["items"] = merge(rows, state["items"], since, now)
            except (OSError, ValueError, ET.ParseError, TypeError):
                state["status"] = "error"
                state["items"] = merge([], state["items"], since, now)
            result[field] = state
        return name, result
    with ThreadPoolExecutor(max_workers=10) as pool:
        current = {p["name"]: {k: v for k, v in previous.get(p["name"], {}).items() if k != "repo"}
                   for p in projects}
        current.update(dict(pool.map(scan, batch)))
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent, delete=False) as tmp:
        json.dump(current, tmp, ensure_ascii=False)
    os.replace(tmp.name, cache)
    return current


def merge(fresh, old, since, now):
    items = {}
    for item in [*fresh, *old]:
        if is_github_release_url(item["url"]):
            continue
        dt = date(item.get("date"))
        if dt and since <= dt <= now:
            items.setdefault(item["url"], item)
    return sorted(items.values(), key=lambda row: row["date"], reverse=True)[:60]


def render(page, footer, cache=None, now=None):
    current = load(cache or STATE / "engineering.json")
    now = now or datetime.now(timezone.utc)
    nav = " · ".join(f'<a href="#{key}">{label}</a>' for key, label in GROUPS.items())
    roster = sources()
    options = "".join(f'<option value="{key}">{label}</option>' for key, label in GROUPS.items())
    parts = [f'<nav><a href="index.html">← AIニュース</a></nav><h1>技術レーダー</h1>'
             f'<p>{len(GROUPS)}分野・{len(roster)}件。公式の技術記事・発表。直近30日、日本時間。</p>'
             '<p class="meta">参照のみは自動収集未設定。取得失敗と新着なしは別です。</p>'
             '<div id="engineering-filter" hidden><label for="engineering-group">分野を絞る</label> '
             f'<select id="engineering-group"><option value="">すべて</option>{options}</select></div>'
             f'<nav aria-label="分野">{nav}</nav>']
    kinds = {"repo": "GitHubリポジトリ", "feed": "公式フィード", "blog": "公式ブログ", "roadmap": "公式ロードマップ", "news": "公式ニュース", "reference": "公式サイト"}
    statuses = {"ok": "取得済み", "partial": "一部取得", "error": "取得失敗"}
    for group, label in GROUPS.items():
        parts.append(f'<section id="{group}" data-engineering-group><h2>{label}</h2>')
        for project in roster:
            if project["group"] != group:
                continue
            name = project["name"]
            state = {k: v for k, v in current.get(name, {}).items() if k != "repo"}
            links, rows = [], []
            for field, kind in kinds.items():
                target = project.get(field)
                if not target or is_github_release_url(target):
                    continue
                sub = state.get(field, {})
                url = (f"https://github.com/{target}" if field == "repo" else target)
                ref = sub.get("reference")
                url = official_url(ref or url, url)
                status = ("参照のみ" if field in {"reference", "repo"} else statuses.get(sub.get("status"), "未取得"))
                if url:
                    links.append(f'<a href="{escape(url)}">{kind}</a>（{status}）')
                rows.extend(sub.get("items", []))
            items = merge(rows, [], now - timedelta(days=30), now)
            alias = project.get("requested_name")
            display_alias = f' <span class="meta">（{escape(alias)}）</span>' if alias else ""
            parts.append(f'<section><h3>{escape(name)}</h3>{display_alias}<p class="meta">{" · ".join(links)}</p>')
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
                if set(project).isdisjoint({"feed", "blog", "news", "roadmap"}):
                    note = "公式サイトへのリンクのみ。"
                elif any(s.get("status") != "ok" for s in state.values()) or not state:
                    note = "一部の取得結果を確認できていません。"
                else:
                    note = "直近30日の掲載なし。"
                parts.append(f'<p class="meta">{note}</p>')
            parts.append("</section>")
        parts.append("</section>")
    parts.append("""<script>
    (() => {
      const select = document.getElementById('engineering-group');
      const apply = () => {
        document.querySelectorAll('[data-engineering-group]').forEach(section => {
          section.hidden = Boolean(select.value && select.value !== section.id);
        });
      };
      select.addEventListener('change', apply);
      document.querySelectorAll('nav[aria-label="分野"] a').forEach(link => {
        link.addEventListener('click', () => { select.value = ''; apply(); });
      });
      document.getElementById('engineering-filter').hidden = false;
    })();
    </script>""")
    return page("技術レーダー", "\n".join(parts), footer)
