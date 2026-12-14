import sqlite3
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch

from radar.sources import org_blogs as blogs


class ArticleGapRecoveryTests(TestCase):
    def setUp(self):
        self.cutoff = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.src = {"url": "https://example.com/blog", "post_prefix": "/blog/",
                    "sparse_index": True, "_scan": {}}

    def test_metadata_attribute_order_and_timestamp(self):
        page = """<meta content='2026-12-13T23:56:00-05:00'
                  name='parsely-pub-date'><title>Release</title>"""
        with patch.object(blogs, "get_text", return_value=page):
            posted, _, title = blogs._article_meta("https://example.com/blog/post")
        self.assertEqual(posted, "2026-12-13T23:56:00-05:00")
        self.assertEqual(title, "Release")

    def test_existing_undated_article_is_retried_and_cache_write_is_not_fatal(self):
        url = "https://example.com/blog/release"
        with (patch.object(blogs, "_known", return_value={url: (None, "old", "Old")}),
              patch.object(blogs, "_article_meta", return_value=("2026-12-13T02:30:00+00:00", "new", "Release")) as probe,
              patch.object(blogs, "_remember", side_effect=sqlite3.OperationalError("database is locked"))):
            items = blogs._one(self.src, self.cutoff, f"<a href='{url}'>Release</a>")
        probe.assert_called_once()
        self.assertEqual([(i.url, i.title) for i in items], [(url, "Release")])
        self.assertEqual(self.src["_scan"]["details"], [{"reason": "cache_locked", "url": url}])

    def test_gap_keeps_public_path_and_later_dated_items(self):
        self.src["_probe_cap"] = 1
        page = ("<a href='/blog/missing?key=not-public'>Missing</a>"
                "<a href='/blog/unknown'>Unknown</a>"
                "<a href='/blog/2026-12-13/known'>Known</a>")
        with (patch.object(blogs, "_known", return_value={}),
              patch.object(blogs, "_article_meta", return_value=None)):
            got = blogs._one(self.src, self.cutoff, page)
        self.assertEqual(len(got), 1)
        self.assertEqual(self.src["_scan"]["details"], [
            {"reason": "article_fetch", "url": "https://example.com/blog/missing"},
            {"reason": "undated_article", "url": "https://example.com/blog/missing"},
            {"reason": "probe_limit", "url": "https://example.com/blog/unknown"},
        ])

    def test_exactly_at_limit_is_not_truncation(self):
        self.src["_item_cap"] = 1
        with (patch.object(blogs, "_known", return_value={}),
              patch.object(blogs, "_article_meta", return_value=None)):
            got = blogs._one(self.src, self.cutoff, "<a href='/blog/2026-12-13/post'>Post</a>")
        self.assertEqual(len(got), 1)
        self.assertEqual(self.src["_scan"], {})
