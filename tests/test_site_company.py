import json
import sqlite3
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from radar import cli, collect, site, store, taxonomy, topics


class SiteCompanyTests(unittest.TestCase):
    def test_company_groups_jst_dates_and_labels_empty_title_with_url(self):
        older = site.Article(
            anchor="older", title="Previous day", url="https://example.com/older",
            date=datetime.fromisoformat("2026-12-08T14:59:00+00:00"),
            source="Fixture", topic="", score=0, also=(),
        )
        newer = site.Article(
            anchor="newer", title=" ", url="https://example.com/newer?a=1&b=2",
            date=datetime.fromisoformat("2026-12-08T15:00:00+00:00"),
            source="Fixture", topic="", score=0,
            also=(("Related", "https://example.com/related"),),
        )
        page = site._company_page(site.Company("Fixture", "fixture"), [older, newer], "Fixture")
        later, earlier = page.split('<section class="article-day" aria-labelledby="day-2026-12-08">')
        self.assertIn('<time datetime="2026-12-09">2026-12-09</time>', later)
        self.assertIn('aria-label="2026-12-09のURLをすべてコピー"', later)
        self.assertIn('>https://example.com/newer?a=1&amp;b=2</a>', later)
        self.assertIn('id="newer"', later)
        self.assertIn('00:00 · Fixture', later)
        self.assertIn('https://example.com/related', later)
        self.assertNotIn('id="older"', later)
        self.assertIn('id="older"', earlier)
        self.assertIn('>Previous day</a>', earlier)
        self.assertIn('23:59 · Fixture', earlier)

    def test_classify_and_legacy_authors_command_only_allow_reading_judge(self):
        reading, author = Mock(), Mock()
        with (patch.object(cli, "load_env"), patch.object(store, "init"),
              patch.dict(sys.modules, {"radar.classify": Mock(classify=reading),
                                       "radar.authors": Mock(judge=author)}),
              patch.object(topics, "judge") as topic,
              patch.object(topics, "judge_org") as org,
              patch.object(topics, "judge_cases") as cases):
            self.assertEqual(cli.main(["classify", "--limit", "7"]), 0)
            self.assertEqual(cli.main(["authors"]), 0)
            reading.assert_called_once_with(7)
            for disabled in (topic, org, cases, author):
                disabled.assert_not_called()

    def test_lists_are_complete_without_expanders_or_company_previews(self):
        companies = [site.Company(f"Example {n}", f"example-{n}") for n in range(30)]
        groups = {company: [] for company in [*companies, site.OTHER]}
        now = datetime.now(timezone.utc)
        for n in range(225):
            groups[companies[0]].append(site.Article(
                title=f"Unique article {n}", url=f"https://example.com/{n}",
                date=now, source="Fixture", topic="Fixture", anchor=f"art-{n}", score=1, also=()))
        dashboard = site._index_page(groups, 225, "Fixture")
        self.assertEqual(dashboard.count("<li data-slug="), 31)
        self.assertIn('>Example 29</a></li>', dashboard)
        self.assertNotIn("Unique article", dashboard)
        self.assertNotIn("さらに表示", dashboard)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(site._write_timeline(Path(tmp), groups, "Fixture", 30), 225)
            timeline = (Path(tmp) / "timeline.html").read_text()
        self.assertEqual(timeline.count('<li data-anchor='), 225)
        self.assertIn("Unique article 224", timeline)
        self.assertNotIn("さらに表示", timeline)

    def test_real_site_command_files_each_story_once(self):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.assertNotIn("v2ex", collect.BY_NAME)
        self.assertNotIn("news", collect.BY_NAME)  # Bloomberg is never fetched.
        self.assertIn("news", collect.ITEM_SOURCES)  # Past articles still render.
        self.assertNotIn("nodeseek", collect.BY_NAME)
        self.assertNotIn("nodeseek", collect.ITEM_SOURCES)
        from radar import bodies
        self.assertNotIn("linuxdo", collect.BY_NAME)
        self.assertNotIn("linuxdo", collect.ITEM_SOURCES)
        with patch.object(bodies, "linuxdo", side_effect=AssertionError("retired fetch called")):
            self.assertEqual(bodies.fill(), {})
        entries = [
            ("old-linux", "linuxdo", "Old Linux.do post", "", "model_release", {}, None, 1),
            ("linux-link", "news", "Syndicated Linux.do post", "", "model_release", {}, None, 1),
            ("old-release", "org_blogs", "Old GitHub release", "", "model_release", {}, None, 1),
            ("old-node", "nodeseek", "NodeSeek existing post", "", "model_release", {}, None, 1),
            ("node-link", "news", "NodeSeek syndicated post", "", "model_release", {}, None, 1),
            ("removed", "v2ex", "OpenAI on V2EX", "",
             "model_release", {}, None, 1),
            ("primary", "news", "OpenAI releases a tool",
             "Google, Microsoft and Anthropic are mentioned.", "model_release", {}, None, 1),
            ("body", "news", "A tool for reading text",
             "OpenAI, Microsoft, Anthropic and Google are mentioned.",
             "model_release", {}, None, 1),
            ("joint", "news", "OpenAI and Anthropic announce a joint project",
             "", "model_release", {}, None, 1),
            ("ja", "news", "AnthropicがOpenAIとの違いを説明",
             "", "model_release", {}, None, 1),
            ("official", "org_blogs", "A new release", "Microsoft is a partner.",
             topics.ORG_TOPIC, {"org": "OpenAI"}, "shared", 1),
            ("repost", "news", "A new release is out", "Google is mentioned.",
             "model_release", {}, "shared", 2),
            ("two-official", "org_blogs", "An industry agreement", "",
             topics.ORG_TOPIC, {"org": "OpenAI"}, "both", 1),
            ("also-official", "org_blogs", "An industry agreement", "",
             topics.ORG_TOPIC, {"org": "Anthropic"}, "both", 1),
            ("press", "org_blogs", "An industry report", "OpenAI and Google",
             topics.ORG_TOPIC, {"org": "The Information"}, None, 1),
            ("cursor-old", "org_blogs", "A new editor shortcut", "",
             topics.ORG_TOPIC, {"org": "Cursor"}, None, 1),
            ("xai-old", "org_blogs", "A new API feature", "",
             topics.ORG_TOPIC, {"org": "xAI"}, None, 1),
            ("cursor-joint", "news", "Cursor and xAI announce an integration", "",
             "model_release", {}, None, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db, out = root / "radar.db", root / "site"
            with sqlite3.connect(db) as conn:
                conn.executescript(store.SCHEMA)
                for uid, source, title, body, subject, metrics, cluster, priority in entries:
                    conn.execute("""INSERT INTO items
                        (id,source,source_id,url,title,body,posted_at,fetched_at,metrics,cluster_id)
                        VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (uid, source, uid, "https://www.nodeseek.com/post-1" if uid == "node-link"
                         else "https://www.linux.do/t/topic/1234" if uid == "linux-link"
                         else "https://github.com/openai/codex/releases/tag/1" if uid == "old-release"
                         else f"https://example.com/{uid}", title, body,
                         now, now, json.dumps(metrics), cluster))
                    conn.execute("UPDATE items SET author = ? WHERE id = ?", ("previously-flagged", uid))
                    conn.execute("""INSERT INTO verdicts
                        (item_id,model,taxonomy,judged_at,topic,relevance,noise,priority)
                        VALUES (?,?,?,?,?,?,?,?)""",
                        (uid, "fixture", taxonomy.VERSION, now, "model", 1, 0, priority))
                    if uid == "primary":
                        continue  # New article requires no topic verdict.
                    conn.execute("""INSERT INTO topic_verdicts
                        (item_id,model,version,judged_at,topic,topic_conf) VALUES (?,?,?,?,?,?)""",
                        (uid, "fixture", topics.version(), now, "drop" if uid == "body" else subject, 1))
                conn.execute("""INSERT INTO author_verdicts
                    (author,source,model,judged_at,automated) VALUES (?,?,?,?,?)""",
                    ("previously-flagged", "news", "fixture", now, 1))
            with patch.object(site, "DB", db):
                self.assertEqual(cli.main(["site", "--out", str(out)]), 0)
            self.assertIn("https://linux.do/latest", (out / "index.html").read_text())
            timeline = (out / "timeline.html").read_text()
            self.assertNotIn("Old Linux.do post", timeline)
            self.assertNotIn("Syndicated Linux.do post", timeline)
            index = json.loads((out / "index.json").read_text())
            titles = {row["name"]: {item["title"] for item in row["items"]}
                      for row in index["companies"]}
            self.assertEqual(titles, {
                "OpenAI": {"OpenAI releases a tool", "A new release is out"},
                "Anthropic": {"AnthropicがOpenAIとの違いを説明"},
                "SpaceX SI": {"A new editor shortcut", "A new API feature",
                              "Cursor and xAI announce an integration"},
                "その他": {"A tool for reading text", "An industry report",
                         "OpenAI and Anthropic announce a joint project", "An industry agreement"},
            })
            counts = Counter(i["anchor"] for c in index["companies"] for i in c["items"])
            self.assertEqual(len(counts), 10)
            self.assertTrue(all(n == 1 for n in counts.values()))
            si = next(c for c in index["companies"] if c["name"] == "SpaceX SI")
            self.assertEqual(si["slug"], "xai")
            self.assertIn("Cursor", si["searchAliases"])
            self.assertFalse((out / "c" / "cursor.html").exists())
            self.assertIn("/c/cursor /c/xai 301", (out / "_redirects").read_text())
            si_page = (out / "c" / "xai.html").read_text()
            self.assertIn("A new editor shortcut", si_page)
            self.assertIn("A new API feature", si_page)
            timeline = (out / "timeline.html").read_text()
            self.assertIn("OpenAI and Anthropic announce a joint project", timeline)
            self.assertNotIn("V2EX", timeline)
            self.assertNotIn("NodeSeek", timeline)
            self.assertNotIn("Old GitHub release", timeline)
            dashboard = (out / "index.html").read_text()
            for marker in ('class="dashboard"', 'name="from"', 'name="to"', 'name="unread"'):
                self.assertIn(marker, dashboard)
            openai = next(c for c in index["companies"] if c["name"] == "OpenAI")
            item = openai["items"][0]
            self.assertRegex(item["date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(item["url"].startswith("https://example.com/"))
            self.assertIn(f'data-radar-article="{item["anchor"]}"', timeline)
            self.assertIn(f'data-radar-article="{item["anchor"]}"',
                          (out / "c" / (openai["slug"] + ".html")).read_text())


if __name__ == "__main__":
    unittest.main()


class EngineeringTests(unittest.TestCase):
    def test_release_filters_unstable_and_drafts(self):
        from radar import engineering
        def release(tag, **extra):
            return {"tag_name": tag, "name": tag, "published_at": "2026-12-09T00:00:00Z",
                    "html_url": f"https://github.com/leanprover/lean4/releases/tag/{tag}", **extra}
        rows = [release("v4.36.0"), release("v4.37.0-rc1"), release("nightly-2026-12-10"),
                release("v5.0", prerelease=True), release("v5.1", draft=True)]
        with patch.object(engineering, "read", return_value=json.dumps(rows).encode()):
            self.assertEqual([r["title"] for r in engineering.releases("leanprover/lean4")], ["v4.36.0"])

    def test_engineering_drops_cached_github_releases_without_fetching(self):
        from radar import engineering
        now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        url = "https://github.com/leanprover/lean4/releases/tag/v4.36"
        fixture = [{"name": "Lean 4", "group": "formal", "repo": "leanprover/lean4"}]
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "state.json"
            cache.write_text(json.dumps({"Lean 4": {"repo": {"items": [
                {"title": "Cached GitHub release", "url": url, "date": now.isoformat()}]}}}))
            with patch.object(engineering, "sources", return_value=fixture), patch.object(engineering, "read") as read:
                page = engineering.render(site._page, "Fixture", cache, now)
                self.assertNotIn("Cached GitHub release", page)
                self.assertIn('href="https://github.com/leanprover/lean4"', page)
                self.assertEqual(engineering.refresh(cache, now, force=True), {"Lean 4": {}})
                read.assert_not_called()

    def test_formal_sources_are_separate_and_listed_even_when_empty(self):
        from radar import engineering
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "engineering.json"
            page = engineering.render(site._page, "Fixture", cache)
            self.assertEqual(page.count("<h3>"), 100)
            for label in ("Lean 4", "Quint", "LLVM", "ClickHouse"):
                self.assertIn(f"<h3>{label}</h3>", page)
            self.assertIn('href="#formal"', page)
            self.assertIn('href="#language"', page)
            self.assertIn('href="#database"', page)
            self.assertIn("未取得", page)
            main = site._index_page({site.OTHER: []}, 0, "Fixture")
            self.assertIn('href="engineering.html"', main)
            self.assertNotIn("Quint", main)

    def test_feed_uses_published_and_drops_hiring(self):
        from radar import engineering
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>Release &amp; benchmarks</title><link href="https://duckdb.org/2026/12/01"/>
            <published>2026-12-01T00:00:00Z</published><updated>2026-12-10T00:00:00Z</updated></entry>
          <entry><title>Now hiring</title><link href="https://duckdb.org/jobs/new"/>
            <updated>2026-12-10T00:00:00Z</updated></entry></feed>"""
        with patch.object(engineering, "read", return_value=atom):
            rows = engineering.feed("https://duckdb.org/feed.xml")
        self.assertEqual([(row["title"], row["date"]) for row in rows],
                         [("Release & benchmarks", "2026-12-01T00:00:00+00:00")])

    def test_news_requires_first_party_and_a_real_publication_date(self):
        from radar import engineering, engineering_news
        root = "https://duckdb.org/news"
        good = root + "/new-feature"
        undated = root + "/other-feature"
        def fetch(url, final_url=False):
            values = {
                "https://duckdb.org/robots.txt": b"User-agent: *\nDisallow: /news/private/",
                root: b'<a href="/news/new-feature">yes</a><a href="/news/other-feature">undated</a><a href="https://quint.sh/news/outside-story">third party</a>',
                good: b'<title>News title</title><meta property="article:published_time" content="2026-12-09">',
                undated: b'<title>Not dated</title><meta property="article:modified_time" content="2026-12-09">',
            }
            return (values[url], url) if final_url else values[url]
        items, partial = engineering_news.scan(root, engineering.official_url, fetch,
                                               engineering.entry, engineering.date)
        self.assertEqual([x["url"] for x in items], [good])
        self.assertTrue(partial)

    def test_roster_counts_and_group_filter(self):
        from radar import engineering
        rows = engineering.sources()
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({r["name"] for r in rows}), 100)
        self.assertEqual({r["group"] for r in rows}, set(engineering.GROUPS))
        self.assertEqual(len(engineering.GROUPS), 13)
        self.assertTrue(all(set(r) & {"repo", "feed", "news", "blog", "roadmap", "reference"} for r in rows))
        with tempfile.TemporaryDirectory() as tmp:
            page = engineering.render(site._page, "Fixture", Path(tmp)/"state.json")
            self.assertEqual(page.count("data-engineering-group><h2>"), 13)
            self.assertIn('id="engineering-group"', page)
            self.assertIn("公式サイトへのリンクのみ。", page)
