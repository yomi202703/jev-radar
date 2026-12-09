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
        self.assertIn("nodeseek", collect.BY_NAME)
        entries = [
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
                        (uid, source, uid, f"https://example.com/{uid}", title, body,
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
