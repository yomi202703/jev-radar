from datetime import datetime, timedelta, timezone
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
import io

from radar import coverage, store
from radar.sources import org_blogs

UTC = timezone.utc


def when(day):
    return datetime(2026, 12, day, tzinfo=UTC)


class CoverageTests(TestCase):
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

    def test_skips_only_anthropics_github_releases(self):
        active = org_blogs.feeds()
        self.assertFalse(any(f.get("gh_releases", "").lower().startswith("anthropics/")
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
                self.assertEqual(set(releases.call_args.args[0]), set(names[1:]))

    def test_writer_ordinal_and_missing_html(self):
        raw = next(s for s in org_blogs.feeds() if s["source_id"] == "s_writer_product_changelog")
        page = "<h2>December 2nd, 2026</h2><h3>New feature</h3><p>Details</p>"
        got = org_blogs._one(raw, when(1), rendered=page)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].posted_at.startswith("2026-12-02"))
        with self.assertRaises(org_blogs.Unreadable):
            org_blogs._one(raw, when(1), rendered="<h1>Unrecognized</h1>")

if __name__ == "__main__":
    main()
