"""Publish the radar's selected links as static company pages and a timeline.

The digest decides which stories are worth reading. The site keeps those links
available after delivery and uses the roster to file them without another
judgement. Bodies are useful for matching, but only link metadata is published.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import unicodedata
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from . import coverage, digest, engineering, followed, orgs, schedule, topics
from .discover import mention_pattern
from .followed import FEED_ALIASES, PRESS
from .paths import CONFIG, DB, STATE
from .source_policy import is_known_non_article

JST = timezone(timedelta(hours=9))
SOURCE_LABELS = {
    "org_blogs": "公式ブログ",
    "linuxdo": "linux.do",
    "news": "Bloomberg",
    "theinformation": "The Information",
    "theinformation_feed": "The Information",
    "cases": "事例",
    "hf_trending": "HF トレンド",
    "ux_blogs": "デザインブログ",
}
# The roster also holds catch-all routes and a few scraped placeholder names.
# They do not name individual organisations.
ROSTER_BUCKETS = {"university_other", "independent_researcher",
                  "inference_stack", "devtool_vendor"}
# Common words and ambiguous acronyms require their brand spelling in titles.
# In bodies they often refer to a figure, a protocol, a person's name, etc.
TITLE_ONLY = {
    "apple", "arc", "aya", "bedrock", "cas", "cobalt", "codex", "cognition",
    "command", "copilot", "cursor", "dolma", "elastic", "fair", "figure",
    "firefly", "flux", "gemma", "granite", "hai", "harvey", "inkling", "instinct",
    "kame", "lambda", "lovable", "magic", "mcp", "merlin", "meta", "mila",
    "moonshot", "ode", "oracle", "particle", "perceptron", "perplexity", "pika",
    "poolside", "precisely", "runway", "sail", "seal", "sierra", "snowflake",
    "stripe", "tinker", "turing", "unity", "whisper", "windsurf", "writer",
}
EXTRA_ALIASES = {"Figure AI": ("Figure",), "Oracle": ("Oracle",)}
PAGE_MARKER = "<!-- radar.site -->\n"
WINDOWS_FILENAMES = {"con", "prn", "aux", "nul",
                     *(f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10))}


@dataclass(frozen=True)
class Company:
    name: str
    slug: str


OTHER = Company("その他", "other")


@dataclass(frozen=True)
class Article:
    anchor: str
    title: str
    url: str
    date: datetime
    source: str
    topic: str
    score: float
    also: tuple[tuple[str, str], ...]
    ja: str | None = None  # Japanese rendering of a Chinese title (src/radar/translate.py)


def _token(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _slug(name: str, taken: set[str]) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:72].rstrip("-")
    if not base or base in taken or base in WINDOWS_FILENAMES:
        base = f"{base or 'company'}-{_token(name)}"
    taken.add(base)
    return base


def _roster() -> tuple[dict[str, Company], dict[Company, set[str]], set[str]]:
    taken = {OTHER.slug}
    by_key: dict[str, Company] = {}
    by_name: dict[str, Company] = {}
    names: dict[Company, set[str]] = {}
    for record in sorted(orgs.load(), key=lambda o: o["key"]):
        key = record["key"]
        if key in ROSTER_BUCKETS:
            continue
        label = record["label"]
        company = by_key[key] = Company(label, _slug(key, taken))
        names[company] = {label, *record.get("aliases", ()), *record.get("models", ())}
        for name in (label, *record.get("aliases", ())):
            by_name.setdefault(name.casefold(), company)

    feeds = followed.roster()
    feed_names = {feed["org"].strip() for feed in feeds if feed.get("org")}
    for name in sorted(feed_names | EXTRA_ALIASES.keys(), key=lambda s: (s.casefold(), s)):
        folded = name.casefold()
        company = by_key.get(FEED_ALIASES.get(folded, "")) or by_name.get(folded)
        if company is None:
            company = Company(name, _slug(name, taken))
            names[company] = set()
        by_name[folded] = company
        names[company].update((name, *EXTRA_ALIASES.get(name, ())))
    return by_name, names, taken


def _patterns(names: dict[Company, set[str]]) -> list[tuple[Company, str, re.Pattern, bool]]:
    patterns = []
    for company, terms in names.items():
        for term in sorted(terms):
            term = term.strip()
            if not term:
                continue
            title_only = term.casefold() in TITLE_ONLY
            flags = re.ASCII if term.isascii() else 0
            if title_only:
                term = term[0].upper() + term[1:]
            else:
                flags |= re.IGNORECASE
            patterns.append((company, term if title_only else term.lower(),
                             mention_pattern(term, flags), title_only))
    return patterns


def _headline_company(
    title: str,
    patterns: list[tuple[Company, str, re.Pattern, bool]],
    explicit: set[Company],
) -> Company:
    """File each story once. Mentions in the body aren't subject evidence."""
    title = title.strip()
    lower = title.lower()
    named: set[Company] = set()
    leading: set[Company] = set()
    for company, term, pattern, title_only in patterns:
        if term not in (title if title_only else lower):
            continue
        match = pattern.search(title)
        if match is None:
            continue
        named.add(company)
        # An explicit headline subject, not merely the first name in a list.
        if match.start() == 0 and re.match(r"\s*[:：がは]", title[match.end():]):
            leading.add(company)
    if len(leading) == 1:
        return next(iter(leading))
    if len(named) == 1:
        return next(iter(named))
    # A company route can resolve competing names if the headline names it too.
    # With no recognizable name, a single explicit route is still usable.
    supported = (named & explicit) if named else explicit
    return next(iter(supported)) if len(supported) == 1 else OTHER


def _web_url(url: str) -> bool:
    # HTML escaping preserves the URL but does not make other schemes safe.
    if not url or "\\" in url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urlsplit(url)
        return (parts.scheme in ("http", "https") and bool(parts.hostname)
                and parts.username is None and (parts.port is None or parts.port > 0))
    except ValueError:
        return False


def _article(story: dict, route: str) -> Article:
    seen = {story["url"]}
    also = []
    for item in story["also"]:
        url = item["url"]
        if url not in seen and _web_url(url):
            seen.add(url)
            also.append((SOURCE_LABELS.get(item["source"], "出典"), url))
    subject = story["subject"]
    if subject and subject.startswith(digest.ORG_KEY):
        subject = topics.ORG_TOPIC
    if route.startswith(digest.ORG_KEY) and (not subject or subject in topics.NOT_SENT):
        subject = topics.ORG_TOPIC
    return Article(
        "item-" + _token(story["cluster_id"] or story["id"]),
        story["title"], story["url"], datetime.fromisoformat(story["posted_at"]).astimezone(JST),
        SOURCE_LABELS.get(story["source"], "出典"), topics.LABELS_JA.get(subject, ""),
        story["priority"] or 0,  # digest._stories picks the highest-priority member.
        tuple(also),
    )


def _groups(rows: list[dict]) -> dict[Company, list[Article]]:
    rows = [row for row in rows if not is_known_non_article(row["url"])]
    by_name, names, taken = _roster()
    patterns = [p for p in _patterns(names) if p[0].name not in PRESS]
    # Keep explicit company routes even when a different source wins the cluster.
    explicit_routes = {}
    for row in rows:
        subject = row["subject"] or ""
        if subject.startswith(digest.ORG_KEY):
            explicit_routes[row["id"]] = subject.removeprefix(digest.ORG_KEY).strip()
        elif subject == topics.ORG_TOPIC and row["source"] in topics.GATE_EXEMPT:
            org = (json.loads(row["metrics"] or "{}") or {}).get("org")
            if isinstance(org, str) and org.strip():
                explicit_routes[row["id"]] = org.strip()
    groups = defaultdict(list, {OTHER: []})
    for story in digest._stories(rows):
        route = digest._key_for(story)
        if not route or not _web_url(story["url"]):
            continue
        assigned = {explicit_routes[mid] for mid in story["member_ids"] if mid in explicit_routes}
        if route.startswith(digest.ORG_KEY):
            assigned.add(route.removeprefix(digest.ORG_KEY).strip())
        companies = set()
        for label in sorted(assigned - {""}, key=lambda s: (s.casefold(), s)):
            if label.casefold() in {name.casefold() for name in PRESS}:
                continue
            folded = label.casefold()
            if folded not in by_name:
                # Labels found only in stored routes can come and go with the window.
                by_name[folded] = Company(label, _slug(f"company-{_token(folded)}-{label}", taken))
            companies.add(by_name[folded])
        company = _headline_company(story["title"], patterns, companies)
        groups[company].append(_article(story, route))
    for articles in groups.values():
        articles.sort(key=lambda a: (a.date, a.anchor), reverse=True)
    return dict(sorted(groups.items(), key=lambda pair: (
        pair[0] == OTHER, -len(pair[1]), pair[0].name.casefold(), pair[0].slug)))


def _time(date: datetime, date_only: bool = False) -> str:
    if date_only:
        local = date.date().isoformat()
        return f'<time datetime="{local}">{local}</time>'
    return f'<time datetime="{date.isoformat(timespec="minutes")}">{date:%Y-%m-%d %H:%M}</time>'


def _page(title: str, content: str, footer: str, prefix: str = "",
          toggle: bool = False, dashboard: bool = False) -> str:
    # Show the translation toggle on pages that can display translated titles.
    lang = LANG_TOGGLE if toggle else ""
    body_class = ' class="dashboard"' if dashboard else ""
    return f"""<!doctype html>
{PAGE_MARKER}<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} | ニュースレーダー</title>
<link rel="stylesheet" href="{prefix}style.css">
<script>{LANG_EARLY}</script>
</head>
<body{body_class}>
<main>
{lang}{content}
</main>
<footer>{footer}</footer>
<script>{READ_SCRIPT}</script>
</body>
</html>
"""


def _index_page(groups: dict[Company, list[Article]], count: int, footer: str) -> str:
    rows = []
    for company in groups:
        slug = escape(company.slug)
        rows.append(f'<li data-slug="{slug}"><a href="c/{slug}.html">'
                    f'{escape(company.name)}</a></li>')
    company_list = "\n".join(rows)
    return _page("企業別一覧", f"""
<header class="dash-heading"><div><h1>ニュースレーダー</h1>
<p>{len(groups) - 1}社 · {count}件</p></div>
<nav><a href="timeline.html">全記事タイムライン</a> ·
<a href="sources.html">収集状況</a> ·
<a href="engineering.html">技術レーダー</a> ·
{_external_link("https://linux.do/latest", "linux.do 最新")}</nav></header>
<form class="search dash-filters" id="search" hidden>
<div><label for="query">企業・記事を検索</label><input id="query" name="q" type="search" autocomplete="off"></div>
<div><label for="from">掲載日（開始・JST）</label><input id="from" name="from" type="text" placeholder="YYYY-MM-DD" autocomplete="off" spellcheck="false" data-radar-date aria-describedby="date-status"></div>
<div><label for="to">掲載日（終了・JST）</label><input id="to" name="to" type="text" placeholder="YYYY-MM-DD" autocomplete="off" spellcheck="false" data-radar-date aria-describedby="date-status"></div>
<div><label for="sort">並び順</label><select id="sort" name="sort">
<option value="latest">最新更新順</option><option value="count">件数順</option><option value="name">名前順</option>
</select></div>
<label class="dash-unread"><input id="unread" name="unread" type="checkbox">未閲覧のみ</label>
<button type="reset">リセット</button>
<p class="meta dash-status" id="date-status" role="status"></p>
<p class="meta dash-status" id="search-status" role="status"></p>
<p class="meta dash-storage" id="storage-status">閲覧状況はこのブラウザだけに保存します。</p>
</form>
<ul class="company-grid" id="companies">
{company_list}
</ul>
<script>{SEARCH_SCRIPT}</script>
""", footer, dashboard=True)


def _external_link(url: str, label: str) -> str:
    return f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>'


def _title_link(article: Article) -> str:
    """Render a translated title without losing the original."""
    title = escape(article.title if article.title.strip() else article.url)
    content = (f'<span class="tr-ja" lang="ja">{escape(article.ja)}</span>'
               f'<span class="tr-zh" lang="zh">{title}</span>') if article.ja else title
    marker = '<span class="tr-mark" title="機械翻訳">訳</span>' if article.ja else ""
    tooltip = f' title="{title}"' if article.ja else ""
    return (f'<a href="{escape(article.url)}" target="_blank" rel="noopener" '
            f'data-radar-article="{escape(article.anchor)}"{tooltip}>{content}</a>{marker}')


def _options(options: list[tuple[str, str]]) -> str:
    return "\n".join(f'<option value="{escape(value)}">{escape(label)}</option>'
                     for value, label in options)


def _write_timeline(out: Path, groups: dict[Company, list[Article]], footer: str, days: int) -> int:
    companies = sorted(groups, key=lambda c: (c == OTHER, c.name.casefold(), c.slug))
    by_story: dict[str, tuple[Article, list[int]]] = {}
    for index, company in enumerate(companies):
        for article in groups[company]:
            by_story.setdefault(article.anchor, (article, []))[1].append(index)

    # The serialized order preserves exact scores. The browser can sort by date
    # independently while the public numeric scores are rounded.
    entries = sorted(by_story.values(), key=lambda entry: (
        entry[0].score, entry[0].date, entry[0].anchor), reverse=True)
    sources = sorted({article.source for article, _ in entries}, key=str.casefold)
    labels = sorted({article.topic or "未分類" for article, _ in entries})
    source_indices = {label: index for index, label in enumerate(sources)}
    topic_indices = {label: index for index, label in enumerate(labels)}
    data = {
        "sources": sources,
        "topics": labels,
        "companies": [(company.name, company.slug) for company in companies],
        "items": [
            (article.title, article.url, article.date.timestamp(), source_indices[article.source],
             topic_indices[article.topic or "未分類"], indices, round(article.score, 3),
             article.ja, article.anchor)
            for article, indices in entries
        ],
    }
    _write(out / "items.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")

    latest = sorted(entries, key=lambda entry: entry[0].date, reverse=True)
    rows = []
    for article, indices in latest:
        links = " · ".join(f'<a href="c/{escape(companies[i].slug)}.html">'
                           f'{escape(companies[i].name)}</a>' for i in indices)
        rows.append(
            f'<li data-anchor="{escape(article.anchor)}">{_title_link(article)}'
            f'<div class="meta">{_time(article.date)} JST · {escape(article.source)} · '
            f'{escape(article.topic or "未分類")}</div>'
            f'<div class="meta article-companies">{links}</div></li>')

    # Both The Information feeds share one displayed source and one checkbox.
    source_keys = {label: key for key, label in reversed(SOURCE_LABELS.items())}
    checkboxes = "\n".join(
        f'<label><input type="checkbox" name="source" data-source="{i}" '
        f'value="{escape(source_keys.get(label, "other"))}">{escape(label)}</label>'
        for i, label in enumerate(sources))
    source_field = (f'<fieldset><legend>出典</legend><div class="choices">{checkboxes}</div></fieldset>'
                    if checkboxes else "")
    topic_options = _options([(label, label) for label in labels])
    company_options = _options([(company.slug, company.name) for company in companies])
    article_list = "\n".join(rows)
    count = len(entries)
    all_period = "30日（すべて）" if days == 30 else "すべて"
    _write(out / "timeline.html", _page("全記事タイムライン", f"""
<nav><a href="index.html">← 企業別一覧</a></nav>
<header><h1>全記事タイムライン</h1></header>
<form class="search" id="filters" hidden>
<label for="query">記事タイトルで検索</label>
<input id="query" name="q" type="search" autocomplete="off">
<div class="fields">
<div><label for="days">期間</label><select id="days" name="days">
<option value="30">{all_period}</option><option value="1">24時間</option>
<option value="3">3日</option><option value="7">7日</option>
</select></div>
<div><label for="topic">区分</label><select id="topic" name="topic">
<option value="">すべて</option>{topic_options}</select></div>
<div><label for="company">企業</label><select id="company" name="company">
<option value="">すべて</option>{company_options}</select></div>
<div><label for="sort">並び順</label><select id="sort" name="sort">
<option value="new">新しい順</option><option value="score">注目度順</option>
</select></div>
</div>
{source_field}
</form>
<p class="meta" id="timeline-status" role="status">全{count}件</p>
<ul class="rows" id="timeline">
{article_list}
</ul>
<script>{TIMELINE_SCRIPT}</script>
""", footer, toggle=True))
    return count


def _company_page(company: Company, articles: list[Article], footer: str) -> str:
    days: dict[str, list[str]] = defaultdict(list)
    for article in sorted(articles, key=lambda a: a.date, reverse=True):
        local = article.date.astimezone(JST)
        meta = " · ".join(filter(None, (local.strftime("%H:%M"), escape(article.source),
                                       escape(article.topic))))
        also = ""
        if article.also:
            links = " · ".join(_external_link(url, source) for source, url in article.also)
            also = f'<div class="meta also">関連リンク {links}</div>'
        days[local.date().isoformat()].append(
            f'<li id="{article.anchor}">{_title_link(article)}'
            f'<div class="meta">{meta}</div>{also}</li>')
    sections = [
        f'<section class="article-day" aria-labelledby="day-{day}">'
        f'<div class="day-header"><h2 id="day-{day}"><time datetime="{day}">{day}</time></h2>'
        f'<button type="button" class="day-copy" aria-label="{day}のURLをすべてコピー" hidden>'
        f'URLをすべてコピー</button></div>'
        f'<p class="meta day-copy-status" role="status"></p>'
        f'<textarea class="day-copy-text" aria-label="{day}のURL一覧" readonly hidden></textarea>'
        f'<ul class="rows">{"".join(rows)}</ul></section>'
        for day, rows in days.items()
    ]
    items = "\n".join(sections) if sections else "<p>掲載記事はありません。</p>"
    return _page(company.name, f"""
<nav><a href="../index.html">← 企業別一覧</a> · <a href="../timeline.html">全記事タイムライン</a></nav>
<header><h1>{escape(company.name)}</h1><p>{len(articles)}件 · 日本時間</p></header>
{items}
<script>{DAY_COPY_SCRIPT}</script>
""", footer, "../", toggle=any(a.ja for a in articles))

DAY_COPY_SCRIPT = r"""
(() => {
  for (const section of document.querySelectorAll(".article-day")) {
    const button = section.querySelector(".day-copy");
    const status = section.querySelector(".day-copy-status");
    const field = section.querySelector(".day-copy-text");
    button.hidden = false;
    button.addEventListener("click", async () => {
      const urls = [...new Set([...section.querySelectorAll(".rows a[href]")]
        .map(link => link.getAttribute("href")))];
      const value = urls.join("\n");
      try {
        await navigator.clipboard.writeText(value);
        field.hidden = true;
        status.textContent = urls.length + "件のURLをコピーしました";
      } catch (e) {
        field.value = value;
        field.hidden = false;
        field.focus();
        field.select();
        status.textContent = "自動コピーできませんでした。選択されたURLをコピーしてください。";
      }
    });
  }
})();
"""


# Applied in <head> so a viewer who chose the original never sees a flash of
# translations. Storage can throw (private windows, blocked site data).
LANG_EARLY = ('try{if(localStorage.getItem("radar-lang")==="zh")'
              'document.documentElement.classList.add("orig")}catch(e){}')
LANG_TOGGLE = """<div class="lang" id="lang" hidden><span>表示</span>
<button type="button" data-lang="ja" aria-pressed="true">日本語訳</button>
<button type="button" data-lang="zh" aria-pressed="false">原文</button>
</div>
<script>
(() => {
  const box = document.getElementById("lang");
  const root = document.documentElement;
  const buttons = Array.from(box.querySelectorAll("button"));
  const show = () => {
    const original = root.classList.contains("orig");
    for (const b of buttons) b.setAttribute("aria-pressed", String((b.dataset.lang === "zh") === original));
  };
  box.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const original = button.dataset.lang === "zh";
    root.classList.toggle("orig", original);
    try { localStorage.setItem("radar-lang", original ? "zh" : "ja"); } catch (e) {}
    show();
  });
  show();
  box.hidden = false;
})();
</script>
"""


READ_SCRIPT = """
(() => {
  const key = "radar-read-v1";
  let state = {};
  let persistent = true;
  const refresh = () => {
    try {
      const raw = JSON.parse(localStorage.getItem(key) || "{}");
      if (raw && typeof raw === "object" && !Array.isArray(raw)) state = raw;
    } catch (_) { persistent = false; }
  };
  refresh();
  window.radarRead = { has: id => Number.isFinite(state[id]), persistent: () => persistent };
  const notify = () => window.dispatchEvent(new Event("radar-read-change"));
  const record = event => {
    if (event.defaultPrevented || (event.type === "auxclick" && event.button !== 1)) return;
    const id = event.target.closest("a[data-radar-article]")?.dataset.radarArticle;
    if (!id) return;
    if (persistent) refresh();
    const now = Date.now();
    state[id] = now;
    try {
      for (const [id, seen] of Object.entries(state)) {
        if (now - seen > 90 * 86400000) delete state[id];
      }
      localStorage.setItem(key, JSON.stringify(state));
    } catch (_) { persistent = false; }
    setTimeout(notify, 0);
  };
  document.addEventListener("click", record);
  document.addEventListener("auxclick", record);
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) { refresh(); notify(); }
  });
})();
"""


SEARCH_SCRIPT = """
(() => {
  const form = document.getElementById("search");
  const { q, from, to, sort, unread } = form.elements;
  const grid = document.getElementById("companies");
  const rows = new Map([...grid.children].map(row => [row.dataset.slug, row]));
  const status = document.getElementById("search-status");
  const storage = document.getElementById("storage-status");
  const dateStatus = document.getElementById("date-status");
  const dateFields = [from, to];
  const applied = {from: "", to: ""};
  const parseDate = raw => {
    const value = raw.normalize("NFKC").trim();
    if (!value) return "";
    const match = /^([0-9]{4})([-/])([0-9]{1,2})\\2([0-9]{1,2})$/.exec(value);
    const compact = /^[0-9]{8}$/.test(value);
    if (!match && !compact) return null;
    const [y, m, d] = match ? [match[1], match[3], match[4]] :
      [value.slice(0, 4), value.slice(4, 6), value.slice(6)];
    const iso = y + "-" + m.padStart(2, "0") + "-" + d.padStart(2, "0");
    const stamp = Date.parse(iso + "T00:00:00Z");
    return y !== "0000" && Number.isFinite(stamp) &&
      new Date(stamp).toISOString().slice(0, 10) === iso ? iso : null;
  };
  const showDateErrors = () => {
    const invalid = dateFields.filter(input => input.getAttribute("aria-invalid") === "true");
    dateStatus.textContent = invalid.length
      ? invalid.map(input => input === from ? "開始日" : "終了日").join("・") +
        "を実在する日付（例：2026-12-09）で入力してください。直前の絞り込みを維持しています。"
      : "";
  };
  const commitDate = input => {
    const value = parseDate(input.value);
    if (value === null) input.setAttribute("aria-invalid", "true");
    else {
      input.removeAttribute("aria-invalid");
      input.value = applied[input.name] = value;
    }
    showDateErrors();
  };
  const normalize = text => text.normalize("NFKC").toLowerCase();
  const byName = new Intl.Collator("ja", {sensitivity: "base"});
  const restore = () => {
    const params = new URLSearchParams(location.search);
    q.value = params.get(q.name) || "";
    let invalidURL = false;
    for (const input of dateFields) {
      const raw = params.get(input.name);
      const value = parseDate(raw || "");
      input.removeAttribute("aria-invalid");
      input.value = applied[input.name] = value ?? "";
      if (raw !== null && raw !== input.value) {
        invalidURL = true;
        if (input.value) params.set(input.name, input.value);
        else params.delete(input.name);
      }
    }
    if (invalidURL) {
      const url = new URL(location.href);
      url.search = params.toString();
      history.replaceState(null, "", url);
    }
    showDateErrors();
    sort.value = ["count", "name"].includes(params.get("sort")) ? params.get("sort") : "latest";
    unread.checked = params.get("unread") === "1";
  };
  const save = () => {
    const url = new URL(location.href);
    const filters = {q: q.value.trim(), from: applied.from, to: applied.to,
      sort: sort.value === "latest" ? "" : sort.value, unread: unread.checked ? "1" : ""};
    for (const [key, value] of Object.entries(filters)) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    history.replaceState(null, "", url);
  };

  fetch("index.json").then(r => {
    if (!r.ok) throw new Error("index");
    return r.json();
  }).then(({companies}) => {
    if (companies.some(company => !rows.has(company.slug))) throw new Error("index");
    const render = () => {
      const term = normalize(q.value.trim());
      const {from: start, to: end} = applied;
      const filters = Boolean(term || start || end || unread.checked);
      const invalid = start && end && start > end;
      const matches = invalid ? [] : companies.map(company => {
        const nameMatches = [company.name, ...(company.searchAliases || [])]
          .some(name => normalize(name).includes(term));
        const items = company.items.filter(item =>
          (!start || item.date >= start) &&
          (!end || item.date <= end) &&
          (!unread.checked || !window.radarRead.has(item.anchor)) &&
          (nameMatches || normalize(item.title + " " + (item.ja || "")).includes(term)));
        return {...company, items};
      }).filter(c => !filters || c.items.length > 0);
      matches.sort((a, b) => {
        const name = byName.compare(a.name, b.name);
        if (sort.value === "name") return name;
        if (sort.value === "count") return b.items.length - a.items.length || name;
        return (b.items[0]?.stamp || 0) - (a.items[0]?.stamp || 0) || name;
      });

      const cards = document.createDocumentFragment();
      for (const company of matches) cards.append(rows.get(company.slug));
      grid.replaceChildren(cards);
      status.textContent = invalid ? "開始日は終了日以前にしてください。" :
        matches.length + "カテゴリ · " + matches.reduce((n, c) => n + c.items.length, 0) + "件";
      storage.textContent = window.radarRead.persistent() ?
        "閲覧状況はこのブラウザだけに保存します。" : "このブラウザでは閲覧状況を保存できません。";
    };
    const changed = () => { save(); render(); };
    form.addEventListener("submit", event => {
      event.preventDefault();
      for (const input of dateFields) commitDate(input);
      changed();
    });
    form.addEventListener("input", event => {
      if (!dateFields.includes(event.target)) changed();
    });
    form.addEventListener("keydown", event => {
      if (event.key !== "Enter" || event.isComposing || !dateFields.includes(event.target)) return;
      event.preventDefault();
      commitDate(event.target);
      changed();
    });
    form.addEventListener("change", event => {
      if (dateFields.includes(event.target)) {
        commitDate(event.target);
        changed();
      }
    });
    form.addEventListener("reset", () => setTimeout(() => {
      for (const input of dateFields) commitDate(input);
      changed();
    }, 0));
    window.addEventListener("popstate", () => { restore(); render(); });
    window.addEventListener("radar-read-change", () => {
      if (unread.checked || !window.radarRead.persistent()) render();
    });
    restore();
    render();
    form.hidden = false;
  }).catch(() => {
    status.textContent = "絞り込みデータを読み込めませんでした。";
    form.hidden = false;
  });
})();
"""


TIMELINE_SCRIPT = """
(() => {
  const form = document.getElementById("filters");
  const { q: query, days, topic, company, sort } = form.elements;
  const sources = Array.from(form.querySelectorAll('[name="source"]'));
  const list = document.getElementById("timeline");
  const status = document.getElementById("timeline-status");
  const rows = new Map([...list.children].map(row => [row.dataset.anchor, row]));
  const normalize = text => text.normalize("NFKC").toLowerCase();

  const restore = () => {
    const params = new URLSearchParams(location.search);
    query.value = params.get("q") || "";
    for (const [control, fallback] of [[days, "30"], [topic, ""], [company, ""], [sort, "new"]]) {
      control.value = params.get(control.name) || fallback;
      if (control.selectedIndex === -1) control.value = fallback;
    }
    const selected = new Set((params.get("src") || "").split(","));
    for (const source of sources) source.checked = selected.has(source.value);
  };

  const save = () => {
    const url = new URL(location.href);
    const values = {
      q: query.value.trim(),
      days: days.value === "30" ? "" : days.value,
      src: sources.filter(source => source.checked).map(source => source.value).join(","),
      topic: topic.value,
      company: company.value,
      sort: sort.value === "new" ? "" : sort.value,
    };
    for (const [key, value] of Object.entries(values)) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    history.replaceState(null, "", url);
  };

  fetch("items.json").then(response => {
    if (!response.ok) throw new Error("一覧を読み込めません");
    return response.json();
  }).then(data => {
    const scored = data.items.map(([title, url, date, source, topic, companies, , ja, anchor]) => ({
      title, url, date, source, topic, companies, ja, anchor,
      searchTitle: normalize(ja ? title + " " + ja : title),
    }));
    const newest = [...scored].sort((a, b) => b.date - a.date);
    if (scored.some(article => !rows.has(article.anchor))) throw new Error("timeline");
    const filter = () => {
      const term = normalize(query.value.trim());
      const cutoff = days.value === "30" ? -Infinity : Date.now() / 1000 - Number(days.value) * 86400;
      const selectedSources = new Set(sources.filter(input => input.checked).map(input => Number(input.dataset.source)));
      const companyIndex = data.companies.findIndex(([, slug]) => slug === company.value);
      const ordered = sort.value === "score" ? scored : newest;
      const matches = ordered.filter(article => article.date >= cutoff
        && (!selectedSources.size || selectedSources.has(article.source))
        && (!topic.value || data.topics[article.topic] === topic.value)
        && (companyIndex === -1 || article.companies.includes(companyIndex))
        && article.searchTitle.includes(term));

      status.textContent = matches.length + "件";
      const results = document.createDocumentFragment();
      for (const article of matches) results.append(rows.get(article.anchor));
      list.replaceChildren(results);
    };

    form.addEventListener("submit", event => event.preventDefault());
    form.addEventListener("input", () => { save(); filter(); });
    window.addEventListener("popstate", () => { restore(); filter(); });
    restore();
    filter();
    form.hidden = false;
  }).catch(() => {
    status.textContent += " · 全記事の読み込みに失敗しました";
  });
})();
"""


STYLE = """
:root {
  color-scheme: light dark;
  --background: #f8f7f3;
  --ink: #191e1d;
  --muted: #4d5b56;
  --rule: #d5ddd5;
  --link: #096454;
  --field: #fff;
  font-family: system-ui, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --background: #171d1b;
    --ink: #edf3ef;
    --muted: #b5c8bc;
    --rule: #374840;
    --link: #8cdbc4;
    --field: #222b27;
  }
}
[hidden] { display: none !important; }
* { box-sizing: border-box; }
body {
  margin: 0 auto;
  max-width: 52rem;
  padding: clamp(1rem, 4vw, 2.5rem);
  background: var(--background);
  color: var(--ink);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
header { padding: 1.25rem 0; }
h1 { font-size: clamp(1.9rem, 6vw, 3rem); line-height: 1.2; margin: 0; letter-spacing: .025em; }
header p { margin: .45rem 0 0; color: var(--muted); }
a { color: var(--link); text-underline-offset: .2em; }
a:hover { text-decoration-thickness: .13em; }
nav { font-size: .92rem; }
.search { margin: 0 0 1.25rem; }
.search > label, .fields label, legend { font-weight: 600; }
.search input[type="search"], .search select, button {
  width: 100%;
  margin-top: .35rem;
  padding: .65rem .75rem;
  border: 1px solid var(--muted);
  border-radius: .35rem;
  background: var(--field);
  color: var(--ink);
  font: inherit;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
  gap: .65rem;
  margin-top: .65rem;
}
.fields > div { min-width: 0; }
.fields select, button { min-height: 2.75rem; }
.search fieldset {
  min-width: 0;
  margin: .65rem 0 0;
  padding: .2rem .65rem .45rem;
  border: 1px solid var(--rule);
  border-radius: .35rem;
}
.choices { display: flex; flex-wrap: wrap; column-gap: .9rem; }
.choices label { display: flex; align-items: center; gap: .25rem; min-height: 2.75rem; }
.choices input { margin: 0; flex: none; }
#more { width: auto; max-width: 100%; margin-top: 1rem; cursor: pointer; }
.search p { margin: .35rem 0 0; }
.search p:empty { display: none; }
.rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--rule); }
.rows > li { padding: .8rem 0; border-bottom: 1px solid var(--rule); }
.rows > li:target { outline: 2px solid var(--link); outline-offset: .2rem; }
.rows > li > a { font-weight: 620; }
.article-day + .article-day { margin-top: 1.5rem; }
.day-header { display: flex; align-items: center; justify-content: space-between; gap: .35rem .75rem; flex-wrap: wrap; margin-bottom: .35rem; }
.day-header h2 { margin: 0; font-size: 1.12rem; }
.day-header button { width: auto; margin: 0; padding: .35rem .65rem; font-size: .85rem; cursor: pointer; }
.day-copy-status { margin: 0 0 .35rem; }
.day-copy-status:empty { margin: 0; }
.day-copy-text { display: block; width: 100%; min-height: 5rem; margin: 0 0 .5rem; font: inherit; }
.rows ul { padding-inline-start: 1.25rem; margin-top: .35rem; }
.companies > li { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: .15rem .9rem; }
.meta, footer { color: var(--muted); font-size: .875rem; }
.meta { margin-top: .22rem; }
.companies .meta { margin-top: 0; font-variant-numeric: tabular-nums; }
footer { margin-top: 1.75rem; }
#run-warning { margin: 0 0 1rem; padding: .5rem .85rem; border: 2px solid #b4451f; border-radius: .45rem; font-weight: 620; }
#run-warning p { margin: .2rem 0; }
.tr-zh, .orig .tr-ja, .orig .tr-mark { display: none; }
.orig .tr-zh { display: inline; }
.tr-mark {
  margin-left: .4rem;
  padding: 0 .3rem;
  border: 1px solid var(--rule);
  border-radius: .25rem;
  color: var(--muted);
  font-size: .72rem;
  vertical-align: .1em;
}
.lang { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: .4rem; color: var(--muted); font-size: .875rem; }
.lang button { width: auto; min-height: 2.25rem; margin: 0; padding: .25rem .7rem; cursor: pointer; }
.lang button[aria-pressed="true"] { background: var(--link); border-color: var(--link); color: var(--background); }
body.dashboard { max-width: none; padding: clamp(.75rem, 1.6vw, 1.5rem); }
.dashboard .lang { float: right; }
.dash-heading { padding: .2rem 0 1rem; display: flex; flex-wrap: wrap; align-items: end; gap: .35rem 1rem; }
.dash-heading h1 { font-size: clamp(1.55rem, 3vw, 2.25rem); }
.dash-heading nav { padding-bottom: .15rem; }
.dash-filters { clear: both; display: grid; gap: .4rem .75rem; align-items: end;
  grid-template-columns: minmax(12rem, 2fr) repeat(3, minmax(8rem, 1fr)) auto auto; }
.dash-filters input[data-radar-date] { width: 100%; min-height: 2.75rem; margin-top: .35rem;
  padding: .45rem; border: 1px solid var(--muted); border-radius: .35rem;
  background: var(--field); color: var(--ink); font: inherit; }
.dash-filters select, .dash-filters input[type="search"] { min-height: 2.75rem; padding: .45rem; }
.dash-filters label { display: block; font-size: .85rem; font-weight: 600; }
.dash-filters .dash-unread { display: flex; align-items: center; gap: .3rem; min-height: 2.75rem; }
.dash-status, .dash-storage { grid-column: 1 / -1; }
.company-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  gap: .65rem; list-style: none; margin: 0; padding: 0; align-items: start; }
.company-grid > li { min-width: 0; padding: .6rem .75rem; border: 1px solid var(--rule);
  border-radius: .45rem; background: var(--field); }
.company-grid > li > a { display: block; overflow-wrap: anywhere; }
@media (max-width: 62rem) {
  .dash-filters { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 38rem) {
  .dashboard .lang { float: none; justify-content: start; }
  .dash-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .dash-filters > :first-child { grid-column: 1 / -1; }
}

"""


RUN_STATE_SCRIPT = r"""
(() => {
  const data = JSON.parse(document.getElementById("run-data").textContent);
  const minute = 60000, period = DUE_PERIOD, late = LATE_AFTER, first = FIRST_DUE;
  const at = text => text ? Date.parse(text) : null;
  const runs = data.runs.map(run => ({
    started: at(run.started), published: at(run.published), ended: at(run.ended)}));
  const since = at(data.since);
  const label = time => {
    const jst = new Date(time + 9 * 60 * minute);
    const pad = n => String(n).padStart(2, "0");
    return (jst.getUTCMonth() + 1) + "/" + jst.getUTCDate() + " " +
      pad(jst.getUTCHours()) + ":" + pad(jst.getUTCMinutes());
  };
  const judge = (due, now) => {
    const run = runs.filter(r => r.published && r.started >= due && r.started < due + period)
      .sort((a, b) => a.published - b.published)[0];
    if (run) return {run, state: (run.ended || run.published) > due + late ? "late" : "done"};
    if (now >= due + period) return {state: "missing"};
    return {state: now >= due + late ? "overdue" : "waiting"};
  };
  const lastDue = now => first + Math.floor((now - first) / period) * period;
  const node = (tag, text) => {
    const made = document.createElement(tag);
    made.textContent = text;
    return made;
  };
  // Judged once, at load: a tab left open holds old data, and would call late a
  // run that has published since.
  const show = () => {
    const now = Date.now(), due = lastDue(now), warnings = [];
    const add = (time, text) => warnings.push("⚠ " + label(time) + "の全収集" + text);
    if (due >= since) {
      const {state, run} = judge(due, now);
      if (state === "overdue") add(due, "が遅れています。まだ公開されていません。");
      if (state === "late") add(due, "は遅れました（" + label(run.published) + "公開）。");
      if (!run && due - period >= since && judge(due - period, now).state === "missing")
        add(due - period, "が欠けています。");
    }
    let box = document.getElementById("run-warning");
    if (!box) {
      box = document.createElement("div");
      box.id = "run-warning";
      box.setAttribute("role", "alert");
      document.querySelector("main").prepend(box);
    }
    box.replaceChildren(...warnings.map(text => node("p", text)));
    box.hidden = !warnings.length;
    const list = document.getElementById("run-list");
    if (!list) return;
    const rows = [];
    for (let d = due; d >= since && d > now - LISTED; d -= period) {
      const {state, run} = judge(d, now);
      const text = {done: run && label(run.published) + " 公開",
        late: run && "遅れ（" + label(run.published) + " 公開）",
        overdue: "遅れ（未公開）", missing: "欠け", waiting: "実行待ち・実行中"}[state];
      rows.push(node("li", label(d) + "の回 · " + text));
    }
    list.replaceChildren(...(rows.length ? rows : [node("li", "対象の回はまだありません。")]));
  };
  show();
})();
"""


def _run_state() -> str:
    record = schedule.load_record(STATE / "full_runs.json")
    if record is None:
        return ""
    runs = sorted(record["runs"].values(), key=lambda run: run["published"])
    last = (f"全収集の最後の公開 {_time(schedule.parse(runs[-1]['published']).astimezone(JST))}"
            if runs else "全収集の公開はまだありません")
    data = json.dumps({"since": record["since"], "runs": runs}).replace("<", "\\u003c")
    values = {"DUE_PERIOD": schedule.PERIOD, "LATE_AFTER": schedule.LATE_AFTER,
              "LISTED": schedule.LISTED}
    script = RUN_STATE_SCRIPT.replace(
        "FIRST_DUE", str(int(schedule.FIRST_DUE.timestamp() * 1000)))
    for name, span in values.items():
        script = script.replace(name, str(int(span.total_seconds() * 1000)))
    return (f'<div id="run-state">{last}</div>'
            f'<script type="application/json" id="run-data">{data}</script>'
            f"<script>{script}</script>")


def _write(path: Path, content: str) -> None:
    # Replace full files so a stopped build cannot leave half an index behind.
    fh = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=path.parent, delete=False)
    tmp = Path(fh.name)
    try:
        with fh:
            fh.write(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _translations(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        return dict(conn.execute("SELECT src, ja FROM translations WHERE ja != src").fetchall())
    except sqlite3.OperationalError:  # a database from before the table existed
        return {}


def published_titles(days: int = 30) -> list[str]:
    """The titles `build` would publish over the same window, one per story."""
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = digest._rows(days * 24, resend=True, conn=conn, fixed_window=True, now=now)
    return [s["title"] for s in digest._stories(rows)
            if digest._key_for(s) and _web_url(s["url"])]


def _search_section() -> str:
    state = followed.load_state()

    def day(value: str) -> str:
        return _time(datetime.fromisoformat(value).astimezone(JST))

    vias = {"headline": "資金・買収などの見出し", "bench": "順位表", "mentions": "収集中の言及",
            "providers": "OpenRouter の提供元一覧"}
    boards = {"artificialanalysis": "Artificial Analysis", "arena": "arena.ai",
              "designarena": "Design Arena", "openrouter": "OpenRouter のモデル"}

    def listed(title: str, items: list[str], opened: bool = False) -> str:
        if not items:
            return ""
        return (f'<details{" open" if opened else ""}><summary>{title} ({len(items)})</summary>'
                f"<ul>{''.join(items)}</ul></details>")

    parts = ["<h2>発信元の検索（週1回）</h2>"]
    failed = state.get("failed")
    if failed:
        parts.append(f"<p><strong>直近の検索は失敗しました</strong>（{day(failed['at'])} · "
                     f"{escape(failed['reason'])}）。次の回にやり直します。</p>")
    notes = state.get("notes", {})
    if state.get("last_run"):
        said = [f"最後に終わった検索 {day(state['last_run'])}"]
        if "headlines" in notes:
            said.append(f"見出し {int(notes['headlines'])} 件（未読 {int(notes.get('unread', 0))}）")
        if "boards" in notes:
            said.append("順位表で読めたページ・件数: " + "、".join(
                f"{label} {int(notes['boards'].get(key, 0))}" for key, label in boards.items()))
        parts.append(f"<p>{' · '.join(said)}</p>")
    else:
        parts.append("<p>検索はまだ一度も終わっていません。</p>")
    added = []
    for entry in followed.roster():
        if entry not in state.get("added", []):
            continue
        auto = entry.get("auto", {})
        link = (_external_link(entry["url"], entry["org"])
                if coverage.safe_url(entry["url"]) else escape(entry["org"]))
        certainty = (f" · 公式サイトの確かさ {auto['certainty']:.2f}" if "certainty" in auto else "")
        added.append(f"<li><strong>{link}</strong> · {escape(auto.get('added', ''))} · "
                     f"{escape(vias.get(auto.get('via', '').split(':')[0], ''))}{certainty}<br>"
                     f'<span class="meta">{escape(auto.get("evidence", ""))}</span></li>')
    missed = [f"<li><strong>{escape(m['name'])}</strong> · {escape(m['reason'])}<br>"
              f'<span class="meta">{escape(m.get("evidence", ""))}</span></li>'
              for m in sorted(state.get("missed", {}).values(), key=lambda m: m["name"].casefold())]
    waiting = [f"<li>{escape(name)}</li>" for name in state.get("waiting", [])]
    taken_off = [f"<li>{escape(r['name'])} · {day(r['at'])}</li>"
                 for r in state.get("rejected", {}).values()]
    parts += [listed("追加した発信元", added, opened=True), listed("追加しなかった候補と理由", missed),
              listed("まだサイトを調べていない候補", waiting), listed("外した発信元", taken_off)]
    parts.append("<p>検索が足した発信元を外すには、GitHub の Actions で radar を手で実行し、"
                 "remove に社名を入れます（複数はカンマ区切り）。外した社名は二度と提案しません。</p>")
    return "\n".join(p for p in parts if p)


def _sources_page(states: dict, now: datetime, footer: str) -> str:
    from .sources.org_blogs import feeds
    search = _search_section()
    runs = ("""<h2>定時の全収集（直近7日）</h2>
<p>11:10と23:10（日本時間）に始まります。11:50・23:50までに終わらなければ「遅れ」です。</p>
<ul id="run-list"></ul>
<h2>発信元</h2>""" if 'id="run-data"' in footer else "<h2>発信元</h2>")
    by_name, _, _ = _roster()

    def company_name(name: str) -> str:
        match = by_name.get(name.casefold())
        return match.name if match else name

    rows = []
    registered = set()
    counts: dict[str, int] = defaultdict(int)
    labels = {"items": "取得あり", "empty": "期間内の取得0件",
              "partial": "一部取得・再確認待ち", "error": "取得失敗・再試行待ち",
              "unknown": "取得結果未確認", "unconfigured": "発信元未登録"}
    reasons = {"item_limit": "記事上限", "probe_limit": "記事の確認上限",
               "article_fetch": "一部の記事を取得できず", "undated_article": "一部の記事の日付が不明",
               "feed_parse": "フィードの解析が不完全",
               "release_page_limit": "リリースのページ上限",
               "github_accounts_partial": "未応答のGitHubアカウントあり",
               "github_releases_partial": "未応答のリポジトリあり",
               "403": "HTTP 403", "429": "HTTP 429", "Unreadable": "記事一覧・日付を読み取れず"}

    def jst(value):
        return (_time(datetime.fromisoformat(value).astimezone(JST)) if value else "未確認")

    def add(org, name, url, state, default="unknown"):
        status = state.get("status", default)
        counts[status] += 1
        checked = state.get("checked_at")
        stale = checked and now - datetime.fromisoformat(checked) > timedelta(days=2)
        label = labels[status]
        if status in ("items", "empty", "partial"):
            label += f" ({state.get('count', 0)}件)"
        if stale:
            label += "・結果が古い"
        reason = state.get("reason")
        if reason:
            label += "・" + reasons.get(reason, "取得または解析の問題")
        if state.get("older_gap"):
            label += "・30日より前に未確認期間あり"
        if state.get("pending_from"):
            label += "・遡り開始 " + jst(state["pending_from"])
        link = _external_link(url, name) if url and coverage.safe_url(url) else escape(name)
        rows.append((org, name, f"<li><strong>{escape(org)}</strong> · {link}<br>"
                     f'<span class="meta">{escape(label)} · 最終試行 {jst(checked)}'
                     f' · 最終取得完了 {jst(state.get("covered_through"))}</span></li>'))

    for src in feeds():
        label = company_name(src.get("org") or src["name"])
        registered.add(label)
        state = states.get(src["source_id"], {})
        if state.get("identity") != coverage.identity(src):
            state = {}
        add(label, src["name"], src["url"], state)

    roster = json.loads((CONFIG / "github_orgs.json").read_text(encoding="utf-8"))["orgs"]
    ghstate = states.get(coverage.GITHUB_GROUP, {})
    if ghstate.get("identity") != coverage.identity({"url": json.dumps(roster, sort_keys=True)}):
        ghstate = {}
    for entry in roster:
        registered.add(company_name(entry["org"]))
    accounts = ", ".join(sorted({g for entry in roster for g in entry["gh"]}, key=str.casefold))
    add("GitHub", "登録アカウント一括収集（下記）", None, ghstate)
    configured_orgs = {company_name(o["label"]) for o in orgs.load()
                       if o["key"] not in ROSTER_BUCKETS}
    for label in sorted(configured_orgs - registered):
        add(label, "公式ニュース・GitHubの設定なし", None, {}, "unconfigured")
    entries = "\n".join(r[2] for r in sorted(rows, key=lambda r: (r[0].casefold(), r[1].casefold())))
    summary = " · ".join(f"{labels[key]} {counts[key]}" for key in labels if counts[key])
    return _page("収集状況", f"""
<nav><a href="index.html">← 企業別一覧</a></nav>
<h1>発信元の収集状況</h1>
{search}
{runs}
<p>{escape(summary)}</p>
<p>日時は日本時間。件数は収集結果で、掲載件数とは別です。0件でも、一覧やフィードに載っていない発表がないとは言えません。遡りは最大30日です。</p>
<details><summary>GitHub一括収集の対象 ({len(accounts.split(", ")) if accounts else 0}アカウント)</summary>
<p>{escape(accounts)}</p><p>最近作成・更新された公開リポジトリと、その正式リリースを対象にします。全リポジトリの履歴ではありません。個別指定のリリースは上の収集結果とは別に一覧に出ます。</p></details>
<ul class="articles">{entries}</ul>""", footer)


def build(out: Path, days: int = 30) -> dict[str, int]:
    """Write the site and return counts of companies, stories and unassigned stories."""
    if days < 1:
        raise ValueError("--days には 1 以上の整数を指定してください")
    out = out.resolve()
    company_dir = out / "c"
    if out.is_relative_to(STATE.resolve()) or company_dir.resolve() != company_dir:
        raise ValueError("state/ の外にあり、c/ が別の場所を指していない出力先を指定してください")

    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = digest._rows(days * 24, resend=True, conn=conn, fixed_window=True, now=now)
        translations = _translations(conn)
        source_states = coverage.load(conn)

    groups = {company: [replace(a, ja=translations.get(a.title)) for a in articles]
              for company, articles in _groups(rows).items()}
    footer = f"生成 {_time(now.astimezone(JST))}（日本時間） · 直近{days}日間{_run_state()}"
    # Keep old labels searchable after the company cards are combined.
    si_aliases = next((o.get("aliases", []) for o in orgs.load() if o["key"] == "xai"), [])
    index = {"companies": [{
        "name": company.name,
        "slug": company.slug,
        **({"searchAliases": si_aliases} if company.slug == "xai" else {}),
        "count": len(articles),
        "latest": articles[0].date.date().isoformat() if articles else None,
        "items": [{"title": a.title, "anchor": a.anchor, "url": a.url,
                   "date": a.date.date().isoformat(), "stamp": a.date.timestamp(), **({"ja": a.ja} if a.ja else {})}
                  for a in articles],
    } for company, articles in groups.items()]}
    company_dir.mkdir(parents=True, exist_ok=True)
    _write(out / "style.css", STYLE.lstrip())
    count = _write_timeline(out, groups, footer, days)
    pages = set()
    for company, articles in groups.items():
        path = company_dir / f"{company.slug}.html"
        pages.add(path)
        _write(path, _company_page(company, articles, footer))
    _write(out / "index.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n")
    _write(out / "index.html", _index_page(groups, count, footer))
    _write(out / "sources.html", _sources_page(source_states, now, footer))
    _write(out / "engineering.html", engineering.render(_page, footer, now=now))
    # Cloudflare Pages serves the old company URLs as redirects; article IDs
    # are keyed by story, not company, so existing fragment links still work.
    _write(out / "_redirects", "/c/cursor /c/xai 301\n/c/cursor.html /c/xai 301\n")

    # An expired company page should not survive a later build of the same site.
    marker = f"<!doctype html>\n{PAGE_MARKER}".encode()
    for path in company_dir.glob("*.html"):
        if path not in pages and path.is_file() and not path.is_symlink():
            with path.open("rb") as fh:
                generated = fh.read(len(marker)) == marker
            if generated:
                path.unlink()
    return {"companies": len(groups) - 1, "items": count, "other": len(groups[OTHER])}
