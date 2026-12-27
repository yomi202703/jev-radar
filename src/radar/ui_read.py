"""Reading a page without knowing the page: Jev picks the shape, then it repeats.

Until now every signed-in site had a hand-written extractor in this repo - a
selector for the card, a selector for the title, a rule for where the date
hides. Those are assertions about somebody else's markup, and they went stale
the way assertions do: YouTube removed the element ids this radar was reading,
and the source reported zero while being perfectly readable by eye.

This replaces them. The page groups its own repeated structures and says how
many there are, how much text each holds, what they link to; Jev picks which
group is one post, and then which part of it is the title, the link and the
time. The picks are cached per host by the elements' own descriptions, so the
model is asked once - and again only when the page has genuinely changed, which
is exactly when a selector would have gone quiet instead.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from . import events
from .paths import STATE, load_env

PLANS = STATE / "ui_plans.json"
MODEL = "jev-latest"
NONE = "none"
MAX_SHAPES = 30
MAX_PARTS = 60
MIN_REPEATS = 3

# A "shape" is whatever the page repeats: same tag, same test id, same classes.
# No element is favoured for what it is called - the grouping is counting, and
# the choosing is Jev's.
SHAPES = r"""
(args) => {
  const [maxShapes, minRepeats] = args;
  const groups = new Map();
  for (const e of document.body.querySelectorAll('*')) {
    const r = e.getBoundingClientRect();
    if (r.height < 30 || r.width < 100) continue;
    // Two granularities, because a class list is not always the same thing
    // twice: linux.do puts each thread's own tags in it, so grouping by class
    // split one list of topics into a group per tag. The coarse key ignores
    // classes entirely, and which granularity is right is Jev's to say.
    const fine = [e.tagName.toLowerCase(),
                  e.getAttribute('data-testid') || '',
                  [...e.classList].slice(0, 4).sort().join('.')].join('|');
    const coarse = [e.tagName.toLowerCase(),
                    e.getAttribute('data-testid') || '', '*'].join('|');
    const links = e.querySelectorAll('a[href]');
    const times = e.querySelectorAll('time, [datetime], [data-time]');
    const t = (e.innerText || '').replace(/\s+/g, ' ').trim();
    for (const key of (fine === coarse ? [fine] : [fine, coarse])) {
      let g = groups.get(key);
      if (!g) groups.set(key, g = {key, n: 0, links: 0, times: 0, chars: 0,
                                   samples: []});
      g.n++;
      g.links += links.length;
      g.times += times.length;
      g.chars += t.length;
      // The first instance is not the representative one. On linux.do the first
      // <tr> is the table's header row, so the group of 31 topics showed itself
      // as "topic / author / replies / views / activity" and read as furniture
      // rather than as posts - Jev passed it over for a four-row group that
      // happened to sample a real thread. The sample shown is the instance
      // closest to the group's own average length.
      if (t && g.samples.length < 40) {
        g.samples.push({t: t.slice(0, 180), len: t.length,
                        href: links[0] ? links[0].href : null});
      }
    }
  }
  return [...groups.values()]
    .filter(g => g.n >= minRepeats && g.links > 0 && g.chars > 0)
    .map(g => {
      const mean = g.chars / g.n;
      const pick = g.samples.reduce(
        (a, b) => Math.abs(b.len - mean) < Math.abs(a.len - mean) ? b : a,
        g.samples[0] || {t: '', href: null});
      return {key: g.key, n: g.n,
              links: Math.round(g.links / g.n * 10) / 10,
              times: Math.round(g.times / g.n * 10) / 10,
              chars: Math.round(mean),
              sample: pick.t, href: pick.href};
    })
    .sort((a, b) => b.n * b.chars - a.n * a.chars)
    .slice(0, maxShapes);
}
"""

# Everything inside one instance of the chosen shape that could be a title, a
# link or a time, described in the page's own terms.
PARTS = r"""
(args) => {
  const [key, maxParts] = args;
  const [tag, testid, cls] = key.split('|');
  const sigOf = e => [e.tagName.toLowerCase(), e.getAttribute('data-testid') || '',
                      [...e.classList].slice(0, 4).sort().join('.'),
                      e.getAttribute('href') !== null ? 'href' : '',
                      (e.getAttribute('datetime') || e.getAttribute('data-time') ||
                       e.getAttribute('title')) !== null ? 'dt' : ''].join('|');
  const all = [...document.body.querySelectorAll('*')].filter(e => {
    if (e.tagName.toLowerCase() !== tag) return false;
    if ((e.getAttribute('data-testid') || '') !== testid) return false;
    return (cls === '*' ||
            [...e.classList].slice(0, 4).sort().join('.') === cls) &&
           (e.innerText || '').trim().length > 0;
  });
  if (!all.length) return [];
  // Not the first one, for the same reason the sample is not: linux.do's first
  // <tr> is the header row, and enumerating its innards offered Jev a column
  // sorter where a post should have been, so title, link and time all came back
  // none. The instance nearest the group's average length is the one shown.
  const lens = all.map(e => (e.innerText || '').trim().length);
  const mean = lens.reduce((a, b) => a + b, 0) / lens.length;
  let hit = all[0], best = Infinity;
  for (let i = 0; i < all.length; i++) {
    const d = Math.abs(lens[i] - mean);
    if (d < best) { best = d; hit = all[i]; }
  }
  const out = [];
  // One card is a stack of wrappers that all report the same text. Showing the
  // same thing eight times crowds out the elements that differ - on one site the
  // permalink and the <time> sat past the cap behind seven identical divs.
  const seen = new Set();
  // A description is not unique: a card can hold thirty divs of one class, and
  // the first of them is an empty wrapper. So each candidate also
  // says which one it is among its own kind, counted over every descendant -
  // the same walk the extractor does, or the counts would not line up.
  const seq = new Map();
  for (const e of hit.querySelectorAll('*')) {
    const sig = sigOf(e);
    const nth = seq.get(sig) || 0;
    seq.set(sig, nth + 1);
    if (out.length >= maxParts) continue;
    const text = (e.innerText || '').replace(/\s+/g, ' ').trim();
    const href = e.getAttribute('href');
    const dt = e.getAttribute('datetime') || e.getAttribute('data-time') ||
               e.getAttribute('title');
    if (!text && !href && !dt) continue;
    if (e.children.length > 3 && href === null) continue;
    const dedup = [e.tagName.toLowerCase(), text, href || '', dt || ''].join('');
    if (seen.has(dedup)) continue;
    seen.add(dedup);
    out.push({
      i: out.length,
      sig: sig + '#' + nth,
      tag: e.tagName.toLowerCase(),
      href: href ? e.href : null,
      datetime: dt || null,
      text: text.slice(0, 120)
    });
  }
  return out;
}
"""

# Apply the plan to every instance on the page.
EXTRACT = r"""
(args) => {
  const [key, titleSig, linkSig, timeSig, authorSig] = args;
  const [tag, testid, cls] = key.split('|');
  const sigOf = e => [e.tagName.toLowerCase(), e.getAttribute('data-testid') || '',
                      [...e.classList].slice(0, 4).sort().join('.'),
                      e.getAttribute('href') !== null ? 'href' : '',
                      (e.getAttribute('datetime') || e.getAttribute('data-time') ||
                       e.getAttribute('title')) !== null ? 'dt' : ''].join('|');
  const find = (root, spec) => {
    if (!spec) return null;
    const cut = spec.lastIndexOf('#');
    const sig = spec.slice(0, cut), nth = parseInt(spec.slice(cut + 1), 10);
    let n = 0;
    for (const e of root.querySelectorAll('*')) {
      if (sigOf(e) !== sig) continue;
      if (n === nth) return e;
      n++;
    }
    return null;
  };
  const out = [];
  for (const e of document.body.querySelectorAll('*')) {
    if (e.tagName.toLowerCase() !== tag) continue;
    if ((e.getAttribute('data-testid') || '') !== testid) continue;
    if (cls !== '*' &&
        [...e.classList].slice(0, 4).sort().join('.') !== cls) continue;
    const titleEl = find(e, titleSig);
    const linkEl = find(e, linkSig);
    const timeEl = find(e, timeSig);
    const authorEl = find(e, authorSig);
    const title = titleEl ? (titleEl.innerText || '').replace(/\s+/g, ' ').trim() : '';
    const url = linkEl ? linkEl.href : (titleEl && titleEl.href ? titleEl.href : null);
    const when = timeEl ? (timeEl.getAttribute('datetime') ||
                           timeEl.getAttribute('data-time') ||
                           timeEl.getAttribute('title') ||
                           (timeEl.innerText || '').trim()) : null;
    const body = (e.innerText || '').replace(/\s+/g, ' ').trim();
    // The handle, not the display name: a link to the poster's own place
    // carries it in the href, and that is what a follow needs.
    let author = '';
    if (authorEl) {
      const href = authorEl.getAttribute && authorEl.getAttribute('href');
      const m = href && href.match(/\/(?:user|u|users|people|n|@)?\/?([A-Za-z0-9_.一-鿿-]{2,40})\/?$/);
      author = (m ? m[1] : (authorEl.innerText || '').replace(/\s+/g, ' ').trim());
      author = author.replace(/^@/, '').slice(0, 60);
      // A numeric tail is usually the entry's own permalink caught instead of
      // the poster's page - except where a person IS a numeric uid under /u/.
      // So the path decides, not the shape of the tail.
      const onUserPath = /\/(user|u|users|people|n)\/[^/]+\/?$/.test(href || '');
      if (/^[0-9]+$/.test(author) && !onUserPath) author = '';
    }
    if (!title && !url) continue;
    out.push({title, url, when, author, body: body.slice(0, 1200)});
  }
  return out;
}
"""


def _plans() -> dict:
    try:
        return json.loads(PLANS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_plan(host: str, plan_: dict) -> None:
    data = _plans()
    data[host] = plan_
    try:
        PLANS.parent.mkdir(parents=True, exist_ok=True)
        PLANS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _choose(state: str, instructions: str, criteria: dict[str, str],
            title: str) -> str | None:
    from typesafe_sdk import Choice, TypeSafeClient, TypeSafeError

    criteria = {**criteria, NONE: "どれも当てはまらない"}
    load_env()
    client = TypeSafeClient()
    try:
        resp = client.system_one(
            state=state,
            questions={"pick": Choice(instructions=instructions, criteria=criteria)},
            model=MODEL)
    except TypeSafeError as exc:
        events.emit("error", phase="ui", title=title,
                    error=f"{type(exc).__name__}: {exc}")
        return None
    finally:
        close = getattr(client, "close", None)
        if close:
            close()
    a = resp.answers["pick"]
    events.emit("verdict", phase="ui", model=resp.model, title=title,
                input_tokens=resp.usage.input_tokens,
                answers={"pick": a.choice, "conf": round(float(a.confidence), 3)})
    return None if a.choice == NONE else a.choice


def _shape_desc(s: dict) -> str:
    return (f"{s['n']}個くり返す / 1個あたり本文{s['chars']}文字・"
            f"リンク{s['links']}個・日時属性{s['times']}個 / "
            f"印={s['key']} / 例=「{s['sample']}」")


def _part_desc(p: dict) -> str:
    bits = [f"<{p['tag']}>"]
    if p["href"]:
        bits.append(f"href={p['href'][:80]}")
    if p["datetime"]:
        bits.append(f"日時属性={p['datetime'][:40]}")
    if p["text"]:
        bits.append(f'text="{p["text"]}"')
    return " ".join(bits)


def plan(page: Any, host: str, purpose: str, force: bool = False) -> dict | None:
    """Ask Jev what one entry looks like on this page. Cached per host."""
    cached = _plans().get(host)
    if cached and not force and "author" in cached:
        return cached
    if cached and "author" not in cached:
        print(f"  {host}: 投稿者欄を知らない古い計画なので引き直す")

    shapes = page.evaluate(SHAPES, [MAX_SHAPES, MIN_REPEATS]) or []
    if not shapes:
        return None
    key = _choose(
        state=f"{host} の画面で、くり返し現れる構造の一覧。用途: {purpose}",
        instructions=("この画面で「1件の投稿・記事・動画」1つぶんにあたるまとまりはどれか。"
                      "ページ全体やリスト全体ではなく、1件ぶんを選ぶ。"
                      "同じ一覧の全部の件に当てはまる、いちばん広いまとまりを選ぶこと。"
                      "一覧の一部にしか当てはまらないもの（特定の区分やタグの分だけ）は選ばない。"
                      "ナビゲーション・サイドバー・広告のくり返しは選ばない。"),
        criteria={str(i): _shape_desc(s) for i, s in enumerate(shapes)},
        title=f"{host}: 1件の形")
    if key is None:
        return None
    shape = shapes[int(key)]["key"]

    parts = page.evaluate(PARTS, [shape, MAX_PARTS]) or []
    if not parts:
        return None
    crit = {str(p["i"]): _part_desc(p) for p in parts}
    state = f"{host} の「1件」の中にある要素の一覧。"
    picks: dict[str, str | None] = {}
    for field, question in (
            ("title", "この1件の中身を示している要素はどれか。"
                      "見出しがあれば見出し、無ければ投稿本文そのもの。"
                      "作者名・日時・操作ボタンだけの要素は選ばない。"),
            ("link", "この1件そのものへのリンクはどれか。"
                     "作者・話題・サイト内の別画面へのリンクではない。"),
            ("author", "この1件を投稿した人を示している要素はどれか。"
                       "その人のページへのリンクがあればそれを選ぶ（@ 名・ユーザー名が取れる方）。"
                       "表示名だけのテキストしか無ければそれでよい。"
                       "話題名・グループ名・サイト名・日時・操作ボタンは選ばない。"
                       "無ければ none。"),
            ("time", "この1件が投稿された日時を示している要素はどれか。"
                     "「3時間前」のような相対表記のテキストではなく、"
                     "日時属性を持つ要素があればそちらを選ぶ。"
                     "日時属性の値そのものが1つの日時として読めるものを選ぶこと。"
                     "複数の日時が混ざった説明文や、日時ではない文字列は選ばない。"
                     "無ければ none。")):
        got = _choose(state=state, instructions=question, criteria=crit,
                      title=f"{host}: {field}")
        picks[field] = parts[int(got)]["sig"] if got is not None else None

    out = {"shape": shape, **picks}
    _save_plan(host, out)
    return out


def _apply(page: Any, p: dict) -> list[dict]:
    return page.evaluate(EXTRACT, [p["shape"], p.get("title"), p.get("link"),
                                   p.get("time"), p.get("author")]) or []


def read(page: Any, host: str, purpose: str) -> list[dict]:
    """Rows from this page, using the cached plan - re-planned if it yields none."""
    p = plan(page, host, purpose)
    if not p:
        return []
    rows = _apply(page, p)
    if rows and any(r["title"] for r in rows):
        return rows
    # The plan no longer fits the page. That is the moment a hand-written
    # selector would have gone quiet, so it is the moment to ask again - and
    # "no rows" is not the only way a plan goes stale: YouTube kept matching
    # the entry shape while every title came back empty, because the heading's
    # class had been renamed under it. A page that yields entries without one
    # readable title is as broken as a page that yields none.
    p = plan(page, host, purpose, force=True)
    return _apply(page, p) if p else rows


# ---------------------------------------------------------------- dates
# Some feeds state no time at all. YouTube's cards say "3 日前", which is an
# age, and an age is not a date. What does state one is the entry's own page, fetched from
# inside the signed-in page so it is the same origin and the same session.
#
# Which of its date fields is the entry's publication time is, again, a choice:
# an answer page carries the question's date and the answer's, a video page
# carries an upload date and a publish date. So the candidates are collected and
# Jev picks, once per host - and the pick is remembered as "this field, this
# many of them in", which is all that stays true for the next entry.
DATE_CANDS = r"""
async (args) => {
  const [url, stopKey] = args;
  // A video page is a megabyte and the date sits well inside it, so the read
  // stops at the field the plan is looking for rather than at a fixed size.
  // Reading only the head was tried and was wrong: YouTube states uploadDate
  // in a microformat block past 400KB, so 250 entries came back undated.
  let t = '';
  try {
    const r = await fetch(url, {credentials: 'include'});
    if (!r.ok) return [];
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    // Stopping the instant the key appears would cut the tag in half and lose
    // the value, so the read carries on for two more chunks after the hit.
    let after = -1;
    while (t.length < 3000000) {
      const {done, value} = await reader.read();
      if (done) break;
      t += dec.decode(value, {stream: true});
      if (after >= 0 && ++after > 2) break;
      if (after < 0 && stopKey && t.includes(stopKey)) after = 0;
    }
    try { await reader.cancel(); } catch (e) {}
  } catch (e) { return []; }
  const out = [];
  const add = (key, value, at) => {
    if (!value || out.length >= 24) return;
    out.push({key, value, ctx: t.slice(Math.max(0, at - 70), at + 40)
                                 .replace(/\s+/g, ' ').slice(-100)});
  };
  const meta = /<meta[^>]+(?:itemprop|property|name)="([^"]*date[^"]*)"[^>]+content="([^"]+)"/gi;
  const timeTag = /<time[^>]+datetime="([^"]+)"/gi;
  const json = /"([A-Za-z_]*(?:date|created_at|publish[A-Za-z_]*|time)[A-Za-z_]*)"\s*:\s*"?([0-9TZ:+\-. ]{8,32})"?/gi;
  let m;
  while ((m = meta.exec(t))) add(m[1], m[2], m.index);
  while ((m = timeTag.exec(t))) add('time[datetime]', m[1], m.index);
  while ((m = json.exec(t))) add(m[1], m[2], m.index);
  return out;
}
"""


def _date_desc(c: dict, nth: int) -> str:
    return f"{c['key']}（同名で{nth}番目）= {c['value']} / 文脈「…{c['ctx']}」"


def date_plan(page: Any, host: str, sample_url: str, sample_title: str = "",
              force: bool = False) -> dict | None:
    """Ask once which date field on an entry's own page is its publication time."""
    plans = _plans()
    key = f"{host}#date"
    if plans.get(key) and not force:
        return plans[key]
    cands = page.evaluate(DATE_CANDS, [sample_url, None]) or []
    if not cands:
        return None
    seq: dict[str, int] = {}
    crit = {}
    for i, c in enumerate(cands):
        nth = seq.get(c["key"], 0)
        seq[c["key"]] = nth + 1
        c["nth"] = nth
        crit[str(i)] = _date_desc(c, nth)
    got = _choose(
        state=(f"{host} の1件のページから拾った日時候補の一覧。 "
               f"その1件は次の URL が指すもの: {sample_url} "
               f"（表示上の見出しは「{sample_title[:160]}」だが、"
               f"見出しは親の質問や特集の題であることがあり、"
               f"日時は URL が指す1件そのもののものを選ぶ）。 "
               f"候補は同じページの HTML から機械可読な日時だけを抜き出したもので、"
               f"どれかがこの1件の公開時刻である。"),
        instructions=("この1件が公開された日時を示しているのはどれか。"
                      "更新日時しかないならそれでよい。"
                      "親の質問・別の投稿・取得時刻を指すものは選ばない。"
                      "どれも日時として読めない場合にだけ none。"),
        criteria=crit, title=f"{host}: 日付欄")
    if got is None:
        return None
    pick = cands[int(got)]
    out = {"key": pick["key"], "nth": pick["nth"]}
    _save_plan(key, out)
    return out


def date_for(page: Any, host: str, url: str, plan_: dict) -> str | None:
    """Apply the remembered rule to one entry. One fetch, no model call."""
    cands = page.evaluate(DATE_CANDS, [url, f'"{plan_["key"]}"']) or []
    seq: dict[str, int] = {}
    for c in cands:
        nth = seq.get(c["key"], 0)
        seq[c["key"]] = nth + 1
        if c["key"] == plan_["key"] and nth == plan_["nth"]:
            return c["value"]
    return None


def parse_when(value: Any) -> "datetime | None":
    """A page's own words for a time, turned into an instant - or nothing.

    Only machine-readable forms are accepted: an ISO stamp, an epoch, or a
    written-out date. An age ("3 日前", "5h") is not a date and is refused here
    rather than guessed at, which is why cards that only state an age get their
    entry's page fetched instead.

    A stamp with no zone is read in the machine's own zone. That is a choice,
    and it is the smaller error: these come from feeds that print wall-clock
    time for the reader, so the alternative - calling it UTC - would place a
    Beijing evening post nine hours into the future.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    digits = text.replace(".", "")
    if digits.isdigit() and len(digits) in (10, 13):
        n = int(digits)
        return _sane(datetime.fromtimestamp(n / 1000 if len(digits) == 13 else n,
                                            timezone.utc))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                    "%Y/%m/%d %H:%M", "%Y/%m/%d", "%Y年%m月%d日 %H:%M",
                    "%Y年%m月%d日"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return _sane(dt.astimezone(timezone.utc))


def _sane(dt: "datetime") -> "datetime | None":
    now = datetime.now(timezone.utc)
    if dt > now + timedelta(days=1) or dt.year < 2000:
        return None
    return dt
