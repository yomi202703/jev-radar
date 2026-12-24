from datetime import datetime, timedelta, timezone
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
import io
import sqlite3

from radar import coverage, store
from radar.sources import org_blogs

UTC = timezone.utc


def when(day):
    return datetime(2026, 12, day, tzinfo=UTC)


class CoverageTests(TestCase):
    def test_meta_research_collects_dated_articles_from_current_official_index(self):
        home = "https://research.meta.ai/"
        src = next(x for x in org_blogs.feeds() if x["source_id"] == "s_meta_research_blog")
        self.assertEqual(src["url"], home)
        articles = [
            ("muse-glimmer-1-5", "Muse Glimmer 1.5", 18),
            ("muse-realtime-voice", "Introducing Muse Realtime Voice", 17),
            ("muse-video2-and-image2", "Introducing Muse Video 2 and Muse Image 2", 16),
            ("code-proof-for-everybody", "Code Proof For Everybody", 14),
        ]
        page = '<a href="/models/"><time datetime="2026-12-19">Dec 19</time><h3>Models</h3></a>'
        page += '<a href="https://elsewhere.example/blog/other/"><time datetime="2026-12-19">Dec 19</time><h3>Other</h3></a>'
        page += '<a href="/blog/muse-glimmer-1-5">Image</a>'
        for slug, title, day in articles:
            card = f'<a href="/blog/{slug}"><time datetime="2026-12-{day}">Dec {day}</time><h3>{title}</h3></a>'
            page += card + card
        with patch.object(org_blogs, "get_text", return_value=page) as get:
            got = org_blogs._one(src, when(15))
        get.assert_called_once()
        self.assertEqual(
            [(item.url, item.title, item.author, item.posted_at[:10]) for item in got],
            [(home + "blog/" + slug, title, "Meta", f"2026-12-{day}") for slug, title, day in articles[:3]],
        )

    def test_ibm_bob_rendered_blog_uses_the_articles_own_date(self):
        src = next(x for x in org_blogs.feeds() if x["source_id"] == "s_ibm_bob_blog")
        self.assertTrue(src["render"])
        article = "https://bob.ibm.com/blog/september-2026-release/"
        listing = f'<a href="{article}">Run Bob on your own infrastructure</a><a href="/docs/ide/changelog">Docs</a>'
        post = ('<meta property="og:title" content="Run Bob on your own infrastructure">'
                '<meta property="article:published_time" content="2026-10-01">')
        with (patch.object(org_blogs, "get_text", return_value=post) as get,
              patch.object(org_blogs, "_known", return_value={}),
              patch.object(org_blogs, "_remember")):
            got = org_blogs._one(src, datetime(2026, 9, 30, tzinfo=UTC), rendered=listing)
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], article)
        self.assertEqual([(x.url, x.author, x.posted_at[:10]) for x in got],
                         [(article, "IBM", "2026-10-01")])

    def test_vals_bob_evaluation_is_a_dated_independent_report(self):
        src = next(x for x in org_blogs.feeds() if x["source_id"] == "s_vals_evaluation_reports")
        slug = "/research/ibm-bob-swebench-multimodal"
        def card(href, date):
            return (f'<a href="{href}"><div><span>{date}</span><h3>What About Bob?</h3>'
                    '<p>Independent evaluation.</p></div></a>')
        page = (card(slug, "12/17/2026") * 2 + card("/research/old", "11/17/2026")
                + card("https://elsewhere.example/research/bob", "12/17/2026")
                + '<a href="/research/incidents">Navigation</a>')
        with patch.object(org_blogs, "get_text", return_value=page) as get:
            got = org_blogs._one(src, when(10))
        get.assert_called_once()
        self.assertEqual([(x.url, x.author, x.posted_at[:10], x.body) for x in got],
                         [("https://www.vals.ai" + slug, "Vals AI", "2026-12-17",
                           "Independent evaluation.")])

    def test_recovery_and_expiry(self):
        start, retry = coverage.window(when(1), 4, {}, "feed")
        self.assertFalse(retry)
        first = coverage.result(when(1), start, "feed", {}, "error")
        late = when(9)
        self.assertEqual(coverage.window(late, 4, first, "feed"), (start, True))
        partial = coverage.result(late, start, "feed", first, "partial", 3, "item_limit")
        self.assertIsNone(partial["covered_through"])
        self.assertEqual(partial["pending_from"], start.isoformat())
        done = coverage.result(late, start, "feed", partial, "items", 8)
        self.assertIsNone(done["pending_from"])
        self.assertEqual(done["covered_through"], late.isoformat())
        self.assertFalse(coverage.window(late, 4, partial, "changed-url")[1])
        later = late + timedelta(days=45)
        bounded, _ = coverage.window(later, 4, partial, "feed")
        self.assertEqual(later - bounded, timedelta(days=30))
        self.assertEqual(coverage.result(later, bounded, "feed", partial, "empty")["older_gap"],
                         start.isoformat())

    def test_atomic_and_repeat(self):
        with TemporaryDirectory() as tmp, patch.object(store, "DB", Path(tmp) / "test.db"):
            store.init()
            item = store.Item("org_blogs", "one", "https://example.com/post", "Post")
            result = {"source": coverage.result(when(9), when(1), "feed", {}, "items", 1)}
            with self.assertRaises(AttributeError):
                store.upsert_items([item, object()], source_coverage=result)
            with store.connect() as conn:
                self.assertEqual(coverage.load(conn), {})
                self.assertEqual(conn.execute("SELECT count(*) FROM items").fetchone()[0], 0)
            self.assertEqual(store.upsert_items([item], source_coverage=result), 1)
            self.assertEqual(store.upsert_items([item], source_coverage=result), 0)
            with store.connect() as conn:
                self.assertEqual(coverage.load(conn), result)

    def test_github_paginates_when_recovering(self):
        src = {"gh_releases": "org/repo", "org": "Example", "_recover": True, "_scan": {}}
        seen = []
        def graphql(query):
            seen.append(query)
            page = len(seen)
            return {"repository": {"releases": {
                "pageInfo": {"hasNextPage": page == 1, "endCursor": "NEXT"},
                "nodes": [{"tagName": str(page), "publishedAt": "2026-12-08T00:00:00Z",
                           "url": f"https://github.com/org/repo/releases/tag/{page}"}]}}}
        with patch.object(org_blogs, "_gh_graphql", graphql):
            got = org_blogs._gh_releases(src, when(1))
        self.assertEqual(len(got), 2)
        self.assertIn('after: "NEXT"', seen[1])
        self.assertEqual(src["_scan"], {})

    def test_skips_all_github_releases_but_keeps_new_repositories(self):
        active = org_blogs.feeds()
        self.assertFalse(any(f.get("gh_releases")
                             for f in active))
        self.assertTrue(any(f.get("org") == "Anthropic"
                            and f["url"].startswith("https://www.anthropic.com/")
                            for f in active))
        def repo(name):
            return {"nameWithOwner": name, "url": f"https://github.com/{name}",
                    "createdAt": "2026-12-09T01:00:00Z"}
        names = ["Anthropics/new-repo", "modelcontextprotocol/example", "openai/example"]
        with TemporaryDirectory() as tmp, patch.object(store, "DB", Path(tmp) / "test.db"):
            store.init()
            with (patch.object(org_blogs, "GH_ORGS_BATCH", 9999),
                  patch.object(org_blogs, "_gh_graphql") as graphql,
                  patch.object(org_blogs, "_gh_recent_releases", return_value=[]) as releases,
                  patch.object(org_blogs, "get_text", return_value="")):
                import json
                roster = json.loads((org_blogs.CONFIG / "github_orgs.json").read_text())["orgs"]
                logins = list({gh: o["org"] for o in roster for gh in o["gh"]})
                graphql.return_value = {
                    f"a{logins.index(name.split("/")[0].lower())}":
                        {"p": {"nodes": [repo(name)]}} for name in names
                }
                found = org_blogs._gh_orgs(when(8), {})
                self.assertEqual({it.url for it in found},
                                 {f"https://github.com/{name}" for name in names})
                releases.assert_not_called()

    def test_writer_ordinal_and_missing_html(self):
        raw = next(s for s in org_blogs.feeds() if s["source_id"] == "s_writer_product_changelog")
        page = "<h2>December 2nd, 2026</h2><h3>New feature</h3><p>Details</p>"
        got = org_blogs._one(raw, when(1), rendered=page)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].posted_at.startswith("2026-12-02"))
        with self.assertRaises(org_blogs.Unreadable):
            org_blogs._one(raw, when(1), rendered="<h1>Unrecognized</h1>")

    def test_a_refusal_drawn_in_the_browser_is_no_post(self):
        class Refusing(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"<title>Just a moment...</title><p>Checking your browser</p>")

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Refusing)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/post"
            got = org_blogs._render([{"name": url, "url": url}], idle=False)[url]
        finally:
            server.shutdown()
            server.server_close()
        self.assertIsInstance(got, org_blogs.Unreadable)

    def test_a_locked_cache_does_not_lose_the_posts_of_a_site_map(self):
        src = {"name": "Blog", "url": "https://example.com/blog", "post_prefix": "/blog/", "_scan": {}}
        listing = ("<url><loc>https://example.com/blog/post</loc>"
                   "<lastmod>2026-12-08</lastmod></url>")
        locked = sqlite3.OperationalError("database is locked")
        with (patch.object(org_blogs, "get_text", return_value='<title>Post</title>"datePublished": "2026-12-08"'),
              patch.object(org_blogs, "_known", side_effect=locked),
              patch.object(org_blogs, "_remember", side_effect=locked)):
            got = org_blogs._sitemap_items(src, listing, when(1), None)
        self.assertEqual([x.url for x in got], ["https://example.com/blog/post"])
        self.assertEqual(src["_scan"]["reason"], "cache_locked")

    def test_an_author_in_a_posts_card_takes_no_date_from_it_and_is_no_gap(self):
        cards = "".join(
            f'<div class="card"><a href="/blog/post-{n}"><h3>The headline of the post number {n} here</h3></a>'
            f'<p><a href="/author/writer-{n}">Writer {n}</a></p><time datetime="2026-12-08">Dec 8</time></div>'
            for n in range(5))
        undated = "<title>Writer</title><p>About the writer.</p>"

        def answer(url, **_):
            if url == "https://example.com/blog":
                return cards
            if url.endswith("/author/writer-4"):
                raise OSError("refused")
            return undated

        src = {"name": "Blog", "url": "https://example.com/blog", "_scan": {}}
        with (patch.object(org_blogs, "get_text", side_effect=answer),
              patch.object(org_blogs, "_known", return_value={}),
              patch.object(org_blogs, "_remember")):
            got = org_blogs._one(src, when(1))
        self.assertEqual({x.url for x in got}, {f"https://example.com/blog/post-{n}" for n in range(5)})
        self.assertEqual(src["_scan"], {})


if __name__ == "__main__":
    main()
