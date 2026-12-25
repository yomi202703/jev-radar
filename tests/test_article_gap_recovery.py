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

    def test_changed_article_directories_do_not_include_navigation(self):
        self.src = {"url": "https://hcompany.ai/newsroom", "post_dir": ["/blog/", "/newsroom/"],
                    "sparse_index": True, "article_date_only": True}
        page = """<a href='/pricing'>Pricing</a><a href='/blog/release'>Release</a>
                  <a href='/newsroom/announcement'>Announcement</a>"""
        with (patch.object(blogs, "_known", return_value={}),
              patch.object(blogs, "_remember"),
              patch.object(blogs, "_article_meta", return_value=("2026-12-13T02:30:00+00:00", None, None))):
            urls = [i.url for i in blogs._one(self.src, self.cutoff, page)]
        self.assertEqual(urls, ["https://hcompany.ai/blog/release", "https://hcompany.ai/newsroom/announcement"])

    def test_exact_navigation_path_is_not_a_candidate(self):
        from radar.source_policy import is_known_non_article
        self.assertTrue(is_known_non_article("https://cap.csail.mit.edu/events/?from=home"))
        self.assertFalse(is_known_non_article("https://cap.csail.mit.edu/events/a-real-event"))
        self.assertEqual(blogs._candidates("https://cap.csail.mit.edu/",
                         "<a href='/events'>Events</a>"), [])

    def test_a_link_that_is_no_address_does_not_end_the_reading_of_a_chosen_place(self):
        self.src = {"url": "https://example.com/blog", "post_dir": "/blog/", "auto": {"via": "headline"},
                    "sparse_index": True}
        pages = {"https://example.com/blog/guide": "<title>Guide</title><a href='https://[your-host]/api'>API</a>",
                 "https://example.com/blog/release":
                     "<meta property='article:published_time' content='2026-12-13'><title>Release</title>"}
        with (patch.object(blogs, "_known", return_value={}), patch.object(blogs, "_judged", return_value={}),
              patch.object(blogs, "_keep_judged"), patch.object(blogs, "_remember"),
              patch.object(blogs, "get_text", side_effect=lambda url, **_: pages[url])):
            got = blogs._one(self.src, self.cutoff,
                             "<a href='/blog/guide'>Guide</a><a href='/blog/release'>Release</a>")
        self.assertEqual([i.url for i in got], ["https://example.com/blog/release"])
