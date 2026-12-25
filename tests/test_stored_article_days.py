from datetime import datetime, timedelta, timezone
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
import io
import json

from radar import store
from radar.sources import org_blogs

SITE = "https://lab.example"
CARD, NOTE = 10, 3


def day(ago):
    return f"{datetime.now(timezone.utc) - timedelta(days=ago):%Y-%m-%d}"


def card(path, ago=None):
    dated = f"<time datetime='{day(ago)}'>{day(ago)}</time>" if ago is not None else ""
    return f"<li class='card'><a href='{path}'><h3>The headline of the page at {path}</h3></a>{dated}</li>"


def page(body, head=""):
    return f"<html><head><title>A page</title>{head}</head><body><h1>A page</h1>{body}</body></html>"


POSTS = "".join(card(f"/blog/post-{n}", 12 + n) for n in range(5))
BLOG = {"source_id": "s_blog", "name": "Lab blog", "org": "Lab", "url": f"{SITE}/blog"}
HOME = {"source_id": "s_home", "name": "Lab home", "org": "Lab", "url": f"{SITE}/home"}


class StoredArticleDays(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(store, "DB", Path(tmp.name) / "radar.db")
        db.start()
        self.addCleanup(db.stop)
        store.init()
        self.web = {f"{SITE}/blog/post-{n}": page(f"<p>{day(12 + n)}</p>") for n in range(5)}

    def run_with(self, *sources):
        with (patch.object(org_blogs, "feeds", lambda: [dict(s) for s in sources]),
              patch.object(org_blogs.followed, "roster", lambda: []),
              patch.object(org_blogs, "_gh_orgs", return_value=[]),
              patch.object(org_blogs, "_verified_backfill", return_value=[]),
              patch.object(org_blogs, "get_text", side_effect=lambda url, **_: self.web[url]),
              redirect_stdout(io.StringIO())):
            covered = {}
            store.upsert_items(org_blogs.fetch_org_blogs(30, source_coverage=covered), source_coverage=covered)

    def item(self, path):
        with store.connect() as conn:
            return conn.execute("SELECT posted_at, metrics FROM items WHERE url = ?", (SITE + path,)).fetchone()

    def store_item(self, path, ago, blog):
        store.upsert_items([store.Item(source="org_blogs", source_id=SITE + path, url=SITE + path, title="Stored",
                                       posted_at=day(ago) + "T00:00:00+00:00", metrics={"blog": blog["name"]})])

    def share(self):
        self.web[HOME["url"]] = page("<ul>" + card("/blog/shared") + "".join(
            card(f"/blog/post-{n}") for n in range(5)) + "</ul>")
        self.web[BLOG["url"]] = page("<ul>" + card("/blog/shared", CARD) + POSTS + "</ul>")
        self.web[f"{SITE}/blog/shared"] = page(f"<p>The terms were updated on {day(NOTE)}.</p>")

    def test_a_card_read_after_the_page_sets_the_stored_day_right(self):
        self.share()
        self.run_with(HOME)
        self.assertEqual(self.item("/blog/shared")[0][:10], day(NOTE))
        self.run_with(BLOG)
        self.assertEqual(self.item("/blog/shared")[0][:10], day(CARD))

    def test_two_sources_that_give_a_new_post_in_one_run_store_the_day_of_the_card(self):
        self.share()
        with patch.object(org_blogs, "as_completed", lambda futures: list(futures)):
            self.run_with(HOME, BLOG)
        self.assertEqual(self.item("/blog/shared")[0][:10], day(CARD))

    def test_an_item_whose_page_was_never_opened_takes_the_day_the_page_confirms(self):
        self.store_item("/blog/shared", CARD, BLOG)
        self.share()
        self.web[f"{SITE}/blog/shared"] = page(
            f"<p>Published {day(NOTE)}</p>", f"<meta property='article:published_time' content='{day(NOTE)}'>")
        self.run_with(BLOG)
        self.assertEqual(self.item("/blog/shared")[0][:10], day(NOTE))

    def test_a_listing_another_source_held_leaves_the_site_once_it_no_longer_does(self):
        self.store_item("/blog/all", CARD, BLOG)
        self.web[BLOG["url"]] = page("<ul>" + POSTS + "</ul>")
        self.web[f"{SITE}/blog/all"] = page("<ul>" + POSTS + "</ul>")
        self.web[HOME["url"]] = page("<ul>" + card("/blog/all") + "".join(
            card(f"/blog/post-{n}") for n in range(5)) + "</ul>")
        self.run_with(BLOG, HOME)
        self.run_with(BLOG)
        self.assertIn("no_post", json.loads(self.item("/blog/all")[1]))

    def test_a_listing_on_the_site_under_an_older_day_is_judged(self):
        self.store_item("/blog/all", 33, BLOG)
        self.web[BLOG["url"]] = page("<ul>" + POSTS + "</ul>")
        self.web[f"{SITE}/blog/all"] = page("<ul>" + POSTS + "</ul>")
        self.run_with(BLOG)
        self.assertIn("no_post", json.loads(self.item("/blog/all")[1]))

    def test_an_item_stored_with_a_slash_the_index_leaves_out_takes_the_day_of_the_card(self):
        self.store_item("/blog/shared/", NOTE, BLOG)
        self.share()
        self.web[f"{SITE}/blog/shared/"] = self.web[f"{SITE}/blog/shared"]
        self.run_with(BLOG)
        self.assertEqual(self.item("/blog/shared/")[0][:10], day(CARD))

    def test_a_listing_past_the_item_limit_of_another_source_leaves_the_site(self):
        self.store_item("/blog/all", CARD, BLOG)
        self.web[BLOG["url"]] = page("<ul>" + POSTS + "</ul>")
        self.web[f"{SITE}/blog/all"] = page("<ul>" + POSTS + "</ul>")
        many = [f"/blog/many-{n}" for n in range(70)]
        self.web.update({SITE + path: page(f"<p>{day(1)}</p>") for path in many})
        self.web[HOME["url"]] = page("<ul>" + "".join(card(path, 1) for path in many) + card("/blog/all") + "</ul>")
        for _ in range(3):
            self.run_with(BLOG, HOME)
        self.assertIn("no_post", json.loads(self.item("/blog/all")[1]))


if __name__ == "__main__":
    main()
