"""SQLite store: raw items, Jev verdicts, per-source run status."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable, Iterator

from .paths import DB
from .source_policy import NO_POST

SCHEMA = """
CREATE TABLE IF NOT EXISTS org_source_coverage (
  source_id TEXT PRIMARY KEY,
  state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
  id          TEXT PRIMARY KEY,
  source      TEXT NOT NULL,
  source_id   TEXT NOT NULL,
  url         TEXT NOT NULL,
  title       TEXT NOT NULL,
  author      TEXT,
  body        TEXT,
  lang        TEXT,
  posted_at   TEXT,
  fetched_at  TEXT NOT NULL,
  metrics     TEXT,
  cluster_id  TEXT,
  UNIQUE(source, source_id)
);
CREATE INDEX IF NOT EXISTS idx_items_fetched  ON items(fetched_at);
CREATE INDEX IF NOT EXISTS idx_items_cluster  ON items(cluster_id);

CREATE TABLE IF NOT EXISTS verdicts (
  item_id     TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
  model       TEXT NOT NULL,
  taxonomy    TEXT NOT NULL,
  judged_at   TEXT NOT NULL,
  topic       TEXT,
  topic_conf  REAL,
  relevance   REAL,
  noise       REAL,
  depth       REAL,
  novelty     REAL,
  surprise    REAL,
  hands_on    REAL,
  priority    REAL,
  answers     TEXT
);
CREATE INDEX IF NOT EXISTS idx_verdicts_topic ON verdicts(topic);
CREATE INDEX IF NOT EXISTS idx_verdicts_prio  ON verdicts(priority);

-- The subject an item is delivered under, since 2026-09-28 (the company axis
-- before that). Its own table because the topic list changes on its own
-- clock, and a new list re-judges only this.
CREATE TABLE IF NOT EXISTS topic_verdicts (
  item_id     TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
  model       TEXT NOT NULL,
  version     TEXT NOT NULL,   -- topics.version(): hash of the list and the instruction
  judged_at   TEXT NOT NULL,
  topic       TEXT,
  topic_conf  REAL,
  answers     TEXT
);
CREATE INDEX IF NOT EXISTS idx_topic_verdicts_topic ON topic_verdicts(topic);

-- One verdict per poster, not per post. A moderator bot reformats other
-- people's posts and reposts them: 172 items, all of them
-- "[Workflow] ... Workflow value: 90/100", and they score well because the
-- bodies really do carry method and code. Judging that per item would mean
-- rewording `noise`, which rekeys every verdict in the corpus and costs about
-- a dollar to re-run. There are seven posters with ten or more items that pass,
-- so asking about the poster instead is seven questions.
CREATE TABLE IF NOT EXISTS author_verdicts (
  author      TEXT NOT NULL,
  source      TEXT NOT NULL,
  model       TEXT NOT NULL,
  judged_at   TEXT NOT NULL,
  automated   REAL,            -- Jev's noul: is this a bot reposting in a fixed template
  n_items     INTEGER,         -- what it was judged on, so a re-ask can be justified
  PRIMARY KEY (author, source)
);

-- What a page said its own date was, remembered so the next run does not ask
-- again. An index page offers the same links every day, and most of them are
-- older than the window; without this, each run re-fetches the whole back
-- catalogue to re-learn that.
CREATE TABLE IF NOT EXISTS link_dates (
  url         TEXT PRIMARY KEY,
  posted_at   TEXT,             -- NULL: the page states no date anywhere
  summary     TEXT,             -- the post's own description, if it states one
  title       TEXT,             -- the post's own title, which beats link text
  checked_at  TEXT NOT NULL,
  rules       INTEGER,          -- version of the official reader's rules it was read under
  confirmed   INTEGER,          -- 1: no card moves the day: the page's text agrees with its metadata, or a card gave it
  own_date    INTEGER           -- 1: a date of its own; 0: only other posts' dates; -1: no date
);

-- Whether a page is a listing rather than a post, asked only for the entries
-- whose place of posts the search chose.
CREATE TABLE IF NOT EXISTS listing_checks (
  url         TEXT PRIMARY KEY,
  listing     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  source      TEXT NOT NULL,
  started_at  TEXT NOT NULL,
  status      TEXT NOT NULL,   -- ok | empty | auth_required | error
  fetched     INTEGER NOT NULL DEFAULT 0,
  new_items   INTEGER NOT NULL DEFAULT 0,
  detail      TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_source ON runs(source, started_at);

-- One row per item handed to ChatGPT. The digest window says what is recent;
-- this says what has already gone, which is a different question and the only
-- one that keeps a second pass on the same day from repeating the first. A
-- shorter window cannot do it: an item posted 13 hours ago and judged just now
-- is new to the reader and old to a 12-hour window.
CREATE TABLE IF NOT EXISTS deliveries (
  item_id     TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
  org         TEXT NOT NULL,
  sent_at     TEXT NOT NULL,
  url         TEXT
);
CREATE INDEX IF NOT EXISTS idx_deliveries_sent ON deliveries(sent_at);

-- One row per conversation ever put into the composer, keyed by what was in it.
-- `deliveries` answers "has this item gone out", and it is written after the
-- send is confirmed, which is exactly where it failed: a send the server took
-- but whose reply never appeared was recorded as a failure, wrote nothing here,
-- and the next pass rebuilt the same prompt and sent it again. The owner got
-- three identical xAI conversations that way.
--
-- This is written BEFORE the composer is touched, so the record exists even if
-- everything after it goes wrong. The hash is over the company and the item ids,
-- not the prompt text, because the prompt carries today's date in its first
-- line - hashing that would let the same material through again tomorrow.
CREATE TABLE IF NOT EXISTS sent_digests (
  fingerprint TEXT PRIMARY KEY,
  org         TEXT NOT NULL,
  slug        TEXT NOT NULL,
  n_items     INTEGER,
  attempted_at TEXT NOT NULL,
  url         TEXT,
  state       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sent_digests_at ON sent_digests(attempted_at);

-- Japanese renderings of Chinese titles shown on the site (src/radar/translate.py),
-- keyed by the exact title so each one is paid for once.
CREATE TABLE IF NOT EXISTS translations (
  src        TEXT PRIMARY KEY,
  ja         TEXT NOT NULL,
  model      TEXT NOT NULL,
  created_at TEXT NOT NULL
);

-- What `radar discover` read off each headline, so that a headline is paid for
-- once (src/radar/discover_ai.py).
CREATE TABLE IF NOT EXISTS headline_reads (
  title      TEXT NOT NULL,
  model      TEXT NOT NULL,
  companies  TEXT NOT NULL,   -- JSON list of the company names in it
  raised     TEXT NOT NULL,   -- JSON list: those it tells of money for
  read_at    TEXT NOT NULL,
  question   INTEGER,         -- discover_ai.HEADLINE_QUESTION it answers; NULL stored before the column
  PRIMARY KEY (title, model)
);

-- Workers AI neurons spent, by the UTC day Cloudflare counts them in. The free
-- allocation is one for the translation and the search together.
CREATE TABLE IF NOT EXISTS ai_neurons (
  day      TEXT NOT NULL,
  use      TEXT NOT NULL,
  neurons  REAL NOT NULL,
  PRIMARY KEY (day, use)
);

-- The field-news pages (src/radar/field_news.py): the makers of every field of
-- src/radar/tables/field_news_fields.json whose listing a run has read, and the product pages
-- found in those listings. Names and addresses are bare for the headphones and
-- begin with "<field id>|" for any other field.
CREATE TABLE IF NOT EXISTS field_news_makers (
  maker           TEXT PRIMARY KEY,  -- the entry's name, as above
  first_listed_at TEXT NOT NULL,     -- the run that first read its listing
  entry           TEXT               -- its entry in its field's file at its last whole listing
);
CREATE TABLE IF NOT EXISTS field_news_products (
  url       TEXT PRIMARY KEY,
  maker     TEXT NOT NULL,
  found_at  TEXT NOT NULL,     -- the run that first found the address in the listing
  earlier   INTEGER NOT NULL,  -- 1: found by the run that first read the maker's listing
  listed    INTEGER NOT NULL,  -- 1: in the listing as last read
  read_at   TEXT,              -- the run that last read the page
  read_by   TEXT,              -- a mark of how the entry that read it then reads a page; NULL stored before the column
  name      TEXT,
  picture   TEXT,
  kind      TEXT,              -- one of its field's kinds; NULL for anything else
  price     REAL,              -- NULL: no price, or オープン価格 (see open_price)
  currency  TEXT,
  ended     INTEGER,           -- 1: the page says 生産完了, 生産終了 or 販売終了
  released  TEXT,              -- 発売日 as YYYY-MM-DD, where the page gives one
  open_price INTEGER,          -- with no price: 1 the page says オープン価格, 0 it gives none; NULL stored before the column
  shop_price REAL,             -- the price on the shop page the product page links, where its entry names one
  shop_open  INTEGER           -- 1: that shop page says オープン価格
);
-- A launch news post that links one product page of its maker: the price and
-- 発売日 it gives that product, where the product page gives none.
CREATE TABLE IF NOT EXISTS field_news_posts (
  url       TEXT PRIMARY KEY,
  maker     TEXT NOT NULL,
  read_at   TEXT NOT NULL,
  product   TEXT,              -- the product address the post links, when it links exactly one of the maker's
  price     REAL,
  open_price INTEGER,
  released  TEXT
);
-- A maker that has nothing on the page, and since the run of when; named as in
-- field_news_makers. The row goes once the maker has a product or leaves the settings.
CREATE TABLE IF NOT EXISTS field_news_empty (
  maker     TEXT PRIMARY KEY,
  since     TEXT NOT NULL
);
-- The yen rate of each currency as the last run that could read it saw it.
CREATE TABLE IF NOT EXISTS field_news_rates (
  currency TEXT PRIMARY KEY,
  rate     REAL NOT NULL,
  read_at  TEXT NOT NULL
);

"""


def iso_or_none(value: str | None) -> str | None:
    """`posted_at` as a UTC ISO string, or nothing.

    Every date comparison in this program is a string comparison against an ISO
    cutoff, and SQLite compares whatever it is given. A feed date left in its
    own format therefore does not sort wrong, it sorts as text: `"Mon, 21 Sep
    2026..."` is greater than any `"2026-.."` cutoff, so the item passes every
    window, every day, for good.

    Normalizing at the source would leave the next source free to repeat it, so
    it happens here, where every row goes through one door.
    """
    if not value:
        return None
    text = value.strip()
    try:
        d = datetime.fromisoformat(text)
    except ValueError:
        try:
            d = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def add_neurons(use: str, neurons: float) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO ai_neurons (day, use, neurons) VALUES (?, ?, ?) "
                     "ON CONFLICT (day, use) DO UPDATE SET neurons = neurons + excluded.neurons",
                     (utc_day(), use, neurons))


def neurons_by_day(since: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    with connect() as conn:
        for day, use, neurons in conn.execute(
                "SELECT day, use, neurons FROM ai_neurons WHERE day >= ?", (since,)):
            out.setdefault(day, {})[use] = neurons
    return out


@dataclass
class Item:
    source: str
    source_id: str
    url: str
    title: str
    author: str | None = None
    body: str | None = None
    lang: str | None = None
    posted_at: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        h = hashlib.sha1(f"{self.source}\x00{self.source_id}".encode("utf-8"))
        return h.hexdigest()[:16]

    def state_text(self, body_limit: int = 1600) -> str:
        """The text handed to Jev as `state`. Never invents; only truncates."""
        parts = [f"source: {self.source}", f"title: {self.title}"]
        if self.author:
            parts.append(f"author: {self.author}")
        if self.metrics:
            kv = ", ".join(f"{k}={v}" for k, v in self.metrics.items() if v not in (None, ""))
            if kv:
                parts.append(f"signals: {kv}")
        if self.body:
            body = " ".join(self.body.split())
            parts.append(f"body: {body[:body_limit]}")
        parts.append(f"url: {self.url}")
        return "\n".join(parts)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # A column added after the table existed. The verdicts themselves are
        # keyed by taxonomy version, so the old rows keep NULL here and are
        # re-judged under the new version rather than back-filled.
        have = {r["name"] for r in conn.execute("PRAGMA table_info(verdicts)")}
        if "novelty" not in have:
            conn.execute("ALTER TABLE verdicts ADD COLUMN novelty REAL")
        if "surprise" not in have:
            conn.execute("ALTER TABLE verdicts ADD COLUMN surprise REAL")
        # What was actually put into the composer. Added because it was nowhere:
        # the text lived only in `out/digest/*.txt`, which the next pass
        # overwrites, so "what did I send on the 24th" had no answer. Written
        # before the attempt, so a send that crashed mid-way still leaves its
        # text behind. Old rows keep NULL - that text is gone and pretending
        # otherwise would be worse than the hole.
        have = {r["name"] for r in conn.execute("PRAGMA table_info(sent_digests)")}
        if "prompt" not in have:
            conn.execute("ALTER TABLE sent_digests ADD COLUMN prompt TEXT")
        have = {r["name"] for r in conn.execute("PRAGMA table_info(link_dates)")}
        if "summary" not in have:
            conn.execute("ALTER TABLE link_dates ADD COLUMN summary TEXT")
        if "title" not in have:
            conn.execute("ALTER TABLE link_dates ADD COLUMN title TEXT")
        for column in ("rules", "confirmed", "own_date"):
            if column not in have:
                conn.execute(f"ALTER TABLE link_dates ADD COLUMN {column} INTEGER")
        if "question" not in {r["name"] for r in conn.execute("PRAGMA table_info(headline_reads)")}:
            conn.execute("ALTER TABLE headline_reads ADD COLUMN question INTEGER")
        if "entry" not in {r["name"] for r in conn.execute("PRAGMA table_info(field_news_makers)")}:
            conn.execute("ALTER TABLE field_news_makers ADD COLUMN entry TEXT")
        have = {r["name"] for r in conn.execute("PRAGMA table_info(field_news_products)")}
        for column, kind in (("open_price", "INTEGER"), ("shop_price", "REAL"), ("shop_open", "INTEGER"),
                             ("read_by", "TEXT")):
            if column not in have:
                conn.execute(f"ALTER TABLE field_news_products ADD COLUMN {column} {kind}")


# Counts that grow after a post is first seen. Stored as they were at the first
# sighting, they said almost nothing: measured 2026-09-28 on HN (removed 10-04), first read a
# median 2.8 hours after posting. Refreshed on
# every later sighting instead, so a popularity floor has something to stand on.
# Mirrors bodies.THIN: below this a stored body is a listing row, not the post.
BODY_THIN = 300

# linux.do threads under this many likes are never judged (owner, 2026-09-30).
# Over 9/28-9/30, 2,735 threads were collected and every one was judged; 262
# were delivered, 58 of them at relevance 0.7 or more. A floor of 10 keeps
# 30% of the threads, 97 of the 262 and 33 of the 58.
#
# The count is the one the thread fetch (bodies.linuxdo) saw. It was written
# here that /latest refreshes it on every sighting; it does not - the listing
# collector stores no counts at all - and a like floor added to the thread
# fetch on the same reasoning stopped every linux.do item from being judged
# from 9/30 to 10/3. Removed there on 2026-10-03.
LINUXDO_MIN_LIKES = 10

# Judged once a day, on the morning pass, not every hour (owner, 2026-09-30).
# The hourly passes still collect them, so nothing is missed; they wait
# unjudged until `radar run --cadence slow` (see cli.py).
DAILY_JUDGE = ("linuxdo",)

COUNT_KEYS = ("comments", "score", "likes", "replies", "views",
              "like_count", "posts_count")


def upsert_items(items: Iterable[Item], *, source_coverage: dict | None = None) -> int:
    """Insert new items. An existing (source, source_id) row keeps everything it
    has, except that `COUNT_KEYS` are refreshed and keys it lacks are filled in.

    Returns the count of genuinely new rows so a run can report what it added.
    """
    new = 0
    ts = now_iso()
    with connect() as conn:
        for it in items:
            cur = conn.execute(
                """INSERT OR IGNORE INTO items
                   (id, source, source_id, url, title, author, body, lang, posted_at, fetched_at, metrics)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (it.id, it.source, it.source_id, it.url, it.title, it.author, it.body,
                 it.lang, iso_or_none(it.posted_at), ts,
                 json.dumps(it.metrics, ensure_ascii=False)),
            )
            new += cur.rowcount
            if cur.rowcount or not it.metrics:
                continue
            row = conn.execute("SELECT metrics FROM items WHERE id = ?", (it.id,)).fetchone()
            old = json.loads((row[0] if row else None) or "{}")
            back = old.pop(NO_POST, None)
            merged = {**{k: v for k, v in it.metrics.items() if v is not None}, **old}
            for k in COUNT_KEYS:
                if it.metrics.get(k) is not None:
                    merged[k] = it.metrics[k]
            if merged != old:
                merged["counts_at"] = ts
            if merged != old or back:
                conn.execute("UPDATE items SET metrics = ? WHERE id = ?",
                             (json.dumps(merged, ensure_ascii=False), it.id))
        # Advance collection watermarks only in the transaction that saved the items.
        if source_coverage:
            conn.executemany(
                "INSERT INTO org_source_coverage(source_id, state) VALUES (?, ?) "
                "ON CONFLICT(source_id) DO UPDATE SET state = excluded.state",
                ((key, json.dumps(value, ensure_ascii=False)) for key, value in source_coverage.items()))
    return new


def mark_delivered(item_ids: Iterable[str], org: str, url: str | None) -> int:
    """Remember that these items went out. Sending twice is the thing to avoid."""
    ts = now_iso()
    with connect() as conn:
        n = 0
        for i in item_ids:
            n += conn.execute(
                "INSERT OR IGNORE INTO deliveries (item_id, org, sent_at, url)"
                " VALUES (?,?,?,?)", (i, org, ts, url)).rowcount
    return n


def digest_fingerprint(org: str, item_ids: Iterable[str]) -> str:
    """What was in this conversation, independent of when it was built."""
    joined = "|".join(sorted(set(item_ids)))
    return hashlib.sha256(f"{org}\t{joined}".encode("utf-8")).hexdigest()[:32]


def sent_digest(fingerprint: str) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM sent_digests WHERE fingerprint = ?",
            (fingerprint,)).fetchone()


def open_digest(fingerprint: str, org: str, slug: str, n_items: int,
                prompt: str | None = None) -> None:
    """Record the attempt, and its text, before it is made. Order is the whole point."""
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sent_digests"
            " (fingerprint, org, slug, n_items, attempted_at, url, state, prompt)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (fingerprint, org, slug, n_items, now_iso(), None, "attempted", prompt))


def close_digest(fingerprint: str, state: str, url: str | None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE sent_digests SET state = ?, url = ? WHERE fingerprint = ?",
            (state, url, fingerprint))


def drop_digest(fingerprint: str) -> None:
    """Only for a send the server never took - there the material must go again."""
    with connect() as conn:
        conn.execute("DELETE FROM sent_digests WHERE fingerprint = ?", (fingerprint,))


def delivered_count() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]


def record_run(source: str, status: str, fetched: int = 0, new_items: int = 0,
               detail: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO runs (source, started_at, status, fetched, new_items, detail) VALUES (?,?,?,?,?,?)",
            (source, now_iso(), status, fetched, new_items, detail),
        )


def unjudged(taxonomy_version: str, limit: int | None = None,
             defer: tuple[str, ...] = (), *,
             legacy: tuple[str, ...] = ()) -> list[sqlite3.Row]:
    """Items from active sources waiting for their first verdict.

    `defer` names sources left for a later pass (DAILY_JUDGE on the hourly
    passes). A linux.do thread under LINUXDO_MIN_LIKES is held back always.

    linux.do waits for its thread. The listing row it arrives as is a title, and
    `bodies.linuxdo` fetches the thread for every item regardless of score and
    then drops the verdict to judge again - so the first judgement was always
    thrown away. On 9/28 it was 697 of 1,084 linux.do judgements in 11 hours. An
    item is judged once its body was tried (`body_from`) or was long to begin
    with.

    """
    from .collect import ITEM_SOURCES

    sources = ",".join("?" * len(ITEM_SOURCES))
    versions = (taxonomy_version, *legacy)
    version_slots = ",".join("?" for _ in versions)
    q = f"""SELECT i.* FROM items i
           LEFT JOIN verdicts v ON v.item_id = i.id AND v.taxonomy IN ({version_slots})
           WHERE v.item_id IS NULL
             AND i.source IN ({sources})
             AND NOT (i.source = 'linuxdo'
                      AND coalesce(i.metrics, '') NOT LIKE '%"body_from"%'
                      AND length(coalesce(i.body, '')) < ?)
             AND NOT (i.source = 'linuxdo'
                      AND coalesce(json_extract(i.metrics, '$.like_count'), 0) < ?)
             AND i.source NOT IN ({','.join('?' * len(defer)) or "''"})
           ORDER BY i.fetched_at DESC"""
    args: list[Any] = [*versions, *ITEM_SOURCES, BODY_THIN,
                       LINUXDO_MIN_LIKES, *defer]
    if limit:
        q += " LIMIT ?"
        args.append(limit)
    with connect() as conn:
        return list(conn.execute(q, args))


def save_verdict(item_id: str, model: str, taxonomy: str, fields: dict[str, Any],
                 answers: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO verdicts
               (item_id, model, taxonomy, judged_at, topic, topic_conf, relevance,
                noise, depth, novelty, surprise, hands_on, priority, answers)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (item_id, model, taxonomy, now_iso(), fields.get("topic"),
             fields.get("topic_conf"), fields.get("relevance"), fields.get("noise"),
             fields.get("depth"), fields.get("novelty"), fields.get("surprise"),
             fields.get("hands_on"),
             fields.get("priority"),
             json.dumps(answers, ensure_ascii=False)),
        )


def set_cluster(item_id: str, cluster_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE items SET cluster_id = ? WHERE id = ?", (cluster_id, item_id))


def latest_run_per_source() -> dict[str, sqlite3.Row]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT r.* FROM runs r
               JOIN (SELECT source, MAX(id) AS mx FROM runs GROUP BY source) m
                 ON m.mx = r.id"""
        ).fetchall()
    return {r["source"]: r for r in rows}


def save_topic_verdict(item_id: str, model: str, version: str, topic: str,
                       conf: float, answers: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO topic_verdicts
               (item_id, model, version, judged_at, topic, topic_conf, answers)
               VALUES (?,?,?,?,?,?,?)""",
            (item_id, model, version, now_iso(), topic, conf,
             json.dumps(answers, ensure_ascii=False)),
        )


AUTOMATED_FLOOR = 0.50


def save_author_verdict(author: str, source: str, model: str,
                        automated: float | None, n_items: int) -> None:
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO author_verdicts
               (author, source, model, judged_at, automated, n_items)
               VALUES (?,?,?,?,?,?)""",
            (author, source, model, now_iso(), automated, n_items))


def automated_authors() -> set[tuple[str, str]]:
    """(author, source) pairs Jev called automated reposting."""
    with connect() as conn:
        return {(r["author"], r["source"]) for r in conn.execute(
            "SELECT author, source FROM author_verdicts WHERE automated >= ?",
            (AUTOMATED_FLOOR,))}


def prolific_authors(min_items: int) -> list[sqlite3.Row]:
    """Posters from active sources with `min_items` items past the reading gate.

    The gate matters: a poster with fifty items nobody would read is already
    handled by the item verdicts, and asking about them buys nothing.
    """
    from .collect import ITEM_SOURCES

    sources = ",".join("?" * len(ITEM_SOURCES))
    with connect() as conn:
        return list(conn.execute(
            f"""SELECT i.author, i.source, COUNT(*) AS n
               FROM items i JOIN verdicts v ON v.item_id = i.id
               WHERE i.author IS NOT NULL AND i.author != ''
                 AND i.source IN ({sources})
                 AND v.relevance >= 0.30 AND v.noise <= 0.70
               GROUP BY i.author, i.source
               HAVING n >= ?
               ORDER BY n DESC""", (*ITEM_SOURCES, min_items)))


def author_titles(author: str, source: str, limit: int) -> list[str]:
    with connect() as conn:
        return [r["title"] for r in conn.execute(
            """SELECT i.title FROM items i JOIN verdicts v ON v.item_id = i.id
               WHERE i.author = ? AND i.source = ?
               ORDER BY i.posted_at DESC LIMIT ?""", (author, source, limit))]

