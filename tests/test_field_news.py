import faulthandler
import io
import json
import re
import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from radar import cli
from radar import field_news as fn
from radar import store

NOW = datetime(2026, 12, 14, 3, 0, tzinfo=timezone.utc)


class Site:
    def __init__(self, pages=None):
        self.pages, self.log = dict(pages or {}), []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                site.log.append((time.monotonic(), self.path))
                answer = site.pages.get(self.path.split("#")[0])
                if answer is None:
                    answer = site.pages.get(self.path.split("?")[0])
                if callable(answer):
                    return answer(self)
                status, body, headers = 404, b"not found", {}
                if isinstance(answer, tuple):
                    status, body, *rest = answer
                    headers = rest[0] if rest else {}
                elif answer is not None:
                    status, body = 200, answer
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(status)
                headers = {"Content-Type": "text/html; charset=utf-8", "Access-Control-Allow-Origin": "*", **headers}
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path="", host="127.0.0.1"):
        return f"http://{host}:{self.port}{path}"

    def asked(self, path):
        return [t for t, p in self.log if p.split("?")[0] == path or p == path]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def sitemap(*urls):
    return "<?xml version='1.0'?><urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>" + "".join(
        f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"


def sitemap_index(*urls):
    return "<?xml version='1.0'?><sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>" + "".join(
        f"<sitemap><loc>{u}</loc></sitemap>" for u in urls) + "</sitemapindex>"


def product_html(name, kind="ヘッドホン", price="¥12,800", extra="", head=""):
    return (f"<html><head><title>{name}</title>{head}</head><body><h1>{name}</h1><p class='kind'>{kind}</p>"
            f"<p class='price'>{price}</p>{extra}</body></html>")


def entry(site, name="Maker", **over):
    base = {"name": name, "read": "html", "sitemap": site.url(f"/{name}/sitemap.xml"), "pages": site.url(f"/{name}/p/*"),
            "fields": {"name": "h1", "kind": "p.kind", "price": ["p.price"], "ended": "h1"},
            "kinds": {"有線": "wired", "ワイヤレス": "wireless", "ヘッドホン": "headphones"}}
    base.update(over)
    return base


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for patcher in (patch.object(fn, "PAUSE_S", 0.0), patch.object(store, "DB", Path(self.tmp.name) / "radar.db")):
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init()
        self.sites = []
        self.addCleanup(self.tmp.cleanup)

    def site(self, pages=None):
        site = Site(pages)
        self.sites.append(site)
        self.addCleanup(site.close)
        return site

    def run_once(self, makers, now=NOW):
        return fn.update(makers, now)

    def page(self, makers, now=NOW):
        with patch.object(fn, "rates", return_value={"JPY": 1.0, "USD": 150.0}):
            return fn.shown(makers)

    def rows(self, where=""):
        with store.connect() as conn:
            return conn.execute(f"SELECT * FROM field_news_products {where} ORDER BY url").fetchall()



class ReadingTests(unittest.TestCase):
    def test_price_is_the_amount_after_a_yen_sign_or_before_yen_and_no_other_digits(self):
        import random
        rng = random.Random(2026)
        models = ["WH-1000XM6", "TE-D01q2", "AH-C840NCW", "SRH1540", "IER-M9", "HP-F200", "X2HR/97", "TAE2000LB/97"]
        for _ in range(400):
            amount = rng.choice([980, 1280, 4980, 12800, 35640, 198000, 462000, 1234567])
            shown = f"{amount:,}" if rng.random() < .8 else str(amount)
            jan = "".join(rng.choice("0123456789") for _ in range(13))
            model = rng.choice(models)
            noise = rng.choice([f"{model} ", f"JAN {jan} ", f"{model} {jan} ", f"型番 {model}（{jan}） ", "", f"{rng.randint(1, 99)}mm "])
            text = rng.choice([f"{noise}¥{shown}", f"{noise}￥ {shown}（税込）", f"{noise}{shown}円", f"{noise}{shown} 円（税込）",
                               f"{noise}希望小売価格 ¥{shown} {jan}", f"{jan} {model} {shown}円"])
            self.assertEqual(fn.price_text(text), (float(amount), False), text)

    def test_open_price_in_its_spellings_and_no_price_otherwise(self):
        for text in ("オープン価格", "オープンプライス", "価格：オープン", "希望小売価格 オープン", "オープン", "オープン価格※",
                     "TE-D01 オープンプライス 4549077123456"):
            self.assertEqual(fn.price_text(text), (None, True), text)
        for text in ("", "価格はお問い合わせください", "オープンバック型 ヘッドホン", "4549077123456", "WH-1000XM6", "90 mm 32 Ω"):
            self.assertEqual(fn.price_text(text), (None, False), text)

    def test_a_yen_price_is_shown_where_the_page_also_says_open_price(self):
        self.assertEqual(fn.price_text("オープン価格 ストア価格 ¥35,640"), (35640.0, False))
        self.assertEqual(fn.read_prices(["オープン価格", "¥35,640"]), (35640.0, 0))
        self.assertEqual(fn.read_prices(["", "オープン"]), (None, 1))
        self.assertEqual(fn.read_prices(["", ""]), (None, 0))

    def test_another_currency_is_the_amount_after_its_sign(self):
        self.assertEqual(fn.price_text("$ 279.99 ¥1,998", "USD"), (279.99, False))
        self.assertEqual(fn.price_text("¥ 1,998.00", "USD"), (None, False))

    def test_discontinued_and_release_date(self):
        for word in ("生産完了", "生産終了", "生産終了品", "販売終了"):
            self.assertTrue(fn.ENDED.search(f"【{word}】 TE-D01"), word)
        self.assertEqual(fn.release_of("発売日：2026年9月12日（土）"), "2026-09-12")
        self.assertEqual(fn.release_of("2023年6月23日 発売"), "2023-06-23")
        self.assertEqual(fn.release_of("発売時期 2025年3月"), "2025-03-01")
        self.assertIsNone(fn.release_of("2023年6月23日 発売日は未定"))

    def test_shift_jis_by_every_label_decodes_as_cp932(self):
        text = "①Ⅱ㈱ ヘッドホン"
        for label in sorted(fn.SHIFT_JIS):
            self.assertEqual(fn.decode(text.encode("cp932"), label.upper()), text, label)
        self.assertEqual(fn.decode(('<meta charset="shift_jis">' + text).encode("cp932"), None).split(">", 1)[1], text)
        self.assertEqual(fn.decode(('<meta http-equiv="Content-Type" content="text/html; charset=x-sjis">' + text).encode("cp932"),
                                   None).split(">", 1)[1], text)
        with self.assertRaises(fn.ReadError) as raised:
            fn.decode(b"x", "x-no-such-set")
        self.assertEqual(raised.exception.kind, fn.CHARSET)


class JsonLdTests(unittest.TestCase):
    def read(self, blocks):
        html = "<html><head>" + "".join(f"<script type='application/ld+json'>{json.dumps(b)}</script>" for b in blocks) + "</head></html>"
        maker = {"name": "M", "read": "page", "kinds": {".": "wired"}, "fields": {"kind": "title"}}
        return fn.read_ld(maker, html.replace("</head>", "<title>x</title></head>"), "https://m.example/p")

    def offer(self, price):
        return {"@type": "Offer", "price": price, "priceCurrency": "JPY"}

    def test_product_in_graph_in_main_entity_and_at_the_top(self):
        self.assertEqual(self.read([{"@graph": [{"@type": "WebSite"}, {"@type": "Product", "name": "G", "offers": self.offer("100")}]}])["price"], 100.0)
        self.assertEqual(self.read([{"@type": "WebPage", "mainEntity": {"@type": "Product", "name": "E", "offers": self.offer(200)}}])["price"], 200.0)
        self.assertEqual(self.read([{"@type": "Product", "name": "T", "offers": [self.offer("300")]}])["name"], "T")

    def test_the_first_variants_own_price_not_the_groups_lowest(self):
        group = {"@type": "ProductGroup", "name": "Group",
                 "hasVariant": [{"@type": "Product", "name": "first", "offers": self.offer("19800")},
                                {"@type": "Product", "name": "second", "offers": self.offer("9800")}],
                 "offers": {"@type": "AggregateOffer", "lowPrice": "9800", "highPrice": "19800", "priceCurrency": "JPY"}}
        self.assertEqual(self.read([group])["price"], 19800.0)
        no_own = dict(group, hasVariant=[{"@type": "Product", "name": "first"}])
        self.assertEqual(self.read([no_own])["price"], 9800.0)

    def test_an_aggregate_offer_gives_its_low_price(self):
        thing = {"@type": "Product", "name": "W", "offers": {"@type": "AggregateOffer", "lowPrice": "49.99", "highPrice": "89.99",
                                                             "priceCurrency": "USD"}}
        seen = self.read([thing])
        self.assertEqual((seen["price"], seen["currency"]), (49.99, "USD"))

    def test_a_review_block_without_offers_does_not_hide_the_product(self):
        review = {"@type": "Product", "name": "W", "aggregateRating": {"ratingValue": 5}}
        seen = self.read([{"@type": "Product", "name": "W", "offers": self.offer("1500")}, review])
        self.assertEqual(seen["price"], 1500.0)

    def test_a_product_with_no_offers_beside_a_review_is_read_with_no_price(self):
        seen = self.read([{"@type": "Product", "name": "NoOffer"}, {"@type": "Review", "itemReviewed": {"@type": "Product", "name": "Other",
                                                                                                          "offers": self.offer("5")}}])
        self.assertEqual((seen["name"], seen["price"]), ("NoOffer", None))



class ListingTests(Case):
    def products(self, makers):
        return sorted((p["brand"], p["name"]) for p in self.page(makers))

    def test_sitemaps_robots_does_not_name_and_two_page_patterns(self):
        site = self.site()
        site.pages.update({
            "/A/sitemap.xml": sitemap_index(site.url("/A/sm-products.xml"), site.url("/A/sm-blog.xml")),
            "/A/sm-products.xml": sitemap(site.url("/A/headphones/a1"), site.url("/A/earphones/a2"), site.url("/A/microphones/a3")),
            "/A/sm-blog.xml": sitemap(site.url("/A/headphones/blog")),
            "/A/headphones/a1": product_html("A1", "ヘッドホン"), "/A/earphones/a2": product_html("A2", "有線"),
            "/A/microphones/a3": product_html("A3", "マイク")})
        maker = entry(site, "A", sitemaps=site.url("/A/sm-products.xml"),
                      pages=[site.url("/A/headphones/*"), site.url("/A/earphones/*")])
        run = self.run_once([maker])
        self.assertEqual(self.products([maker]), [("A", "A1"), ("A", "A2")])
        self.assertEqual(run.failed, {})
        self.assertFalse(site.asked("/A/microphones/a3"))
        self.assertFalse(site.asked("/A/headphones/blog"))

    def test_category_feed_followed_page_by_page_to_its_404(self):
        site = self.site()

        def feed(*links):
            return "<rss><channel><link>http://shop.example/</link>" + "".join(f"<item><link>{link}</link></item>" for link in links) + "</channel></rss>"

        site.pages.update({
            "/F/feed/?paged=1": feed(site.url("/F/p/f1"), site.url("/F/p/f2")), "/F/feed/?paged=2": feed(site.url("/F/p/f3")),
            "/F/p/f1": product_html("F1"), "/F/p/f2": product_html("F2"), "/F/p/f3": product_html("F3")})
        maker = entry(site, "F", sitemap=None, feeds=[site.url("/F/feed/?paged={page}")])
        del maker["sitemap"]
        self.run_once([maker])
        self.assertEqual(self.products([maker]), [("F", "F1"), ("F", "F2"), ("F", "F3")])

    def test_listing_pages_whose_pagination_repeats_the_last_page(self):
        site = self.site()
        def cards(*ids):
            return "<ul>" + "".join(f"<li><a href='/L/p/{i}'>x</a></li>" for i in ids) + "</ul><a href='/L/p/nav'>menu</a>"

        site.pages.update({"/L/list?page=1": cards("l1", "l2"), "/L/list?page=2": cards("l3"), "/L/list?page=3": cards("l3"),
                           "/L/list?page=4": cards("l3"), **{f"/L/p/l{i}": product_html(f"L{i}") for i in (1, 2, 3)}})
        maker = entry(site, "L", lists=[{"url": site.url("/L/list?page={page}"), "within": "ul"}])
        del maker["sitemap"]
        self.run_once([maker])
        self.assertEqual(self.products([maker]), [("L", "L1"), ("L", "L2"), ("L", "L3")])
        self.assertEqual(len(site.asked("/L/list?page=3")), 1)
        self.assertEqual(len(site.asked("/L/list?page=4")), 0)
        self.assertFalse(site.asked("/L/p/nav"))

    def test_one_product_per_card_and_per_model_without_its_colour_code(self):
        site = self.site()
        site.pages.update({
            "/C/list": ("<ul class='color-va'><a href='/C/p/jib-black'>b</a><a href='/C/p/jib-white'>w</a></ul>"
                        "<ul class='color-va'><a href='/C/p/push-red'>r</a></ul>"),
            "/C/p/jib-black": product_html("Jib Black"), "/C/p/jib-white": product_html("Jib White"),
            "/C/p/push-red": product_html("Push Red"),
            "/K/sitemap.xml": sitemap(site.url("/K/p/TAE2000LB_97"), site.url("/K/p/TAE2000WT_97"), site.url("/K/p/X2HR_00")),
            "/K/p/TAE2000LB_97": product_html("TAE2000"), "/K/p/TAE2000WT_97": product_html("TAE2000 white"),
            "/K/p/X2HR_00": product_html("X2HR")})
        cards = entry(site, "C", lists=[{"url": site.url("/C/list"), "cards": "ul.color-va"}])
        del cards["sitemap"]
        colours = entry(site, "K", colours={"of": "/p/([^/]+)$", "strip": "(?:LB|WT)_\\d+$|_\\d+$"})
        self.run_once([cards, colours])
        self.assertEqual(self.products([cards, colours]), [("C", "Jib Black"), ("C", "Push Red"), ("K", "TAE2000"), ("K", "X2HR")])
        self.assertFalse(site.asked("/C/p/jib-white"))
        self.assertFalse(site.asked("/K/p/TAE2000WT_97"))

    def test_a_listing_that_fails_partway_or_gives_nothing_changes_nothing(self):
        site = self.site()
        def cards(*ids):
            return "".join(f"<a href='/W/p/{i}'>x</a>" for i in ids)

        site.pages.update({"/W/list?page=1": cards("w1", "w2"), "/W/list?page=2": cards("w3"),
                           "/W/p/w1": product_html("W1"), "/W/p/w2": product_html("W2"), "/W/p/w3": product_html("W3")})
        maker = entry(site, "W", lists=[{"url": site.url("/W/list?page={page}")}])
        del maker["sitemap"]
        site.pages["/W/list?page=2"] = (500, "broken")
        run = self.run_once([maker])
        self.assertIn("W", run.failed)
        self.assertEqual(self.rows(), [])
        with store.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM field_news_makers").fetchone()[0], 0)
        site.pages["/W/list?page=2"] = cards("w3")
        site.pages["/W/list?page=3"] = cards("w3")
        self.run_once([maker])
        self.assertEqual({r["earlier"] for r in self.rows()}, {1})
        self.assertEqual([p["month"] for p in self.page([maker])], [fn.EARLIER] * 3)
        later = NOW + timedelta(days=1)
        site.pages["/W/list?page=2"] = (500, "broken")
        site.pages["/W/list?page=1"] = cards("w1", "w2", "w9")
        self.run_once([maker], later)
        self.assertEqual([r["url"][-2:] for r in self.rows("WHERE listed = 1")], ["w1", "w2", "w3"])
        site.pages["/W/list?page=1"] = "<html>nothing</html>"
        run = self.run_once([maker], later)
        self.assertIn("W", run.failed)
        self.assertEqual(len(self.page([maker])), 3)


class ReadingPageTests(Case):
    def test_json_ld_page_read_by_page(self):
        site = self.site()
        ld = {"@graph": [{"@type": "Product", "name": "J1", "image": "/img/j1.png",
                          "offers": {"@type": "Offer", "price": "9900", "priceCurrency": "JPY"}}]}
        site.pages.update({"/J/sitemap.xml": sitemap(site.url("/J/p/j1")), "/J/p/j1": (
            f"<html><head><title>J1</title><script type='application/ld+json'>{json.dumps(ld)}</script></head><body><p class='kind'>ヘッドホン</p></body></html>")})
        maker = entry(site, "J", read="page", fields={"kind": "p.kind"})
        self.run_once([maker])
        page = self.page([maker])
        self.assertEqual([(p["name"], p["price"], p["kind"]) for p in page], [("J1", "¥9,900", "headphones")])
        self.assertEqual(page[0]["src"], site.url("/img/j1.png"))

    def test_shift_jis_page_keeps_its_characters(self):
        site = self.site()
        body = product_html("TE-D01①Ⅱ㈱", "ヘッドホン", price="12,800円").replace("utf-8", "Shift_JIS").encode("cp932")
        site.pages.update({"/S/sitemap.xml": sitemap(site.url("/S/p/s1")),
                           "/S/p/s1": (200, body, {"Content-Type": "text/html; charset=Shift_JIS"})})
        maker = entry(site, "S")
        self.run_once([maker])
        self.assertEqual([p["name"] for p in self.page([maker])], ["TE-D01①Ⅱ㈱"])

    def test_title_pattern_picture_element_and_currency(self):
        site = self.site()
        site.pages.update({"/T/sitemap.xml": sitemap(site.url("/T/p/t1")), "/T/p/t1": (
            "<html><head><title>Model-T1｜Earphones｜T</title></head><body><p class='kind'>有線</p><p class='price'>$ 49.99</p>"
            "<div class='gallery'><img src='data:image/gif;base64,AAA'><img src='/pic/t1.jpg'></div></body></html>")})
        fields = {"title": "^([^｜]+)｜", "kind": "p.kind", "price": ["p.price"], "picture": {"select": "div.gallery img", "attr": "src"}}
        maker = entry(site, "T", fields=fields, currency="USD")
        self.run_once([maker])
        page = self.page([maker])
        self.assertEqual([(p["name"], p["price"], p["jpy"], p["src"]) for p in page],
                         [("Model-T1", "$49.99", 7498, site.url("/pic/t1.jpg"))])


class ColourAndExtraSourcesTests(Case):
    def test_news_post_and_shop_page_give_what_the_product_page_lacks(self):
        site = self.site()
        site.pages.update({
            "/N/sitemap.xml": sitemap(site.url("/N/p/n1"), site.url("/N/p/n2"), site.url("/N/p/n3")),
            "/N/p/n1": product_html("N1", "有線", price="", extra="<a href='/N/shop/1'>購入</a>"),
            "/N/p/n2": product_html("N2", "有線", price="オープン価格", extra="<a href='/N/shop/2'>購入</a>"),
            "/N/p/n3": product_html("N3", "有線", price="価格はお問い合わせください"),
            "/N/shop/1": "<p class='shop'>￥ 41,800 （税込）</p>", "/N/shop/2": "<p class='shop'>￥ 30,000 （税込）</p>",
            "/N/news.xml": sitemap(site.url("/N/news/1"), site.url("/N/news/2"), site.url("/N/news/3")),
            "/N/news/1": "<html><body><div class='post'>N1 発売日：2026年9月12日（土） 想定市場価格 ￥50,000(税込) <a href='/N/p/n1'>製品</a></div></body></html>",
            "/N/news/2": "<html><body><div class='post'>N2 定価：オープン 想定市場価格 ￥24,000(税込) <a href='/N/p/n2'>製品</a></div></body></html>",
            "/N/news/3": "<html><body><div class='post'>N3 発売日：2026年7月1日 定価 オープン <a href='/N/p/n3'>製品</a></div></body></html>"})
        maker = entry(site, "N", shop={"link": "/N/shop/", "price": ["p.shop"]},
                      news={"sitemap": site.url("/N/news.xml"), "pages": site.url("/N/news/*"), "body": "div.post"})
        self.run_once([maker])
        found = {p["name"]: p for p in self.page([maker])}
        self.assertEqual(found["N1"]["price"], "¥41,800")
        self.assertEqual(found["N1"]["month"], "2026.09")
        self.assertEqual(found["N2"]["price"], "¥24,000")
        self.assertEqual(found["N3"]["price"], "オープン価格")
        self.assertEqual(found["N3"]["month"], "2026.07")

    def test_a_product_with_no_price_shows_no_price_and_a_stored_one_keeps_open_price(self):
        site = self.site()
        site.pages.update({"/P/sitemap.xml": sitemap(site.url("/P/p/a"), site.url("/P/p/b"), site.url("/P/p/c")),
                           "/P/p/a": product_html("Open", "有線", price="オープン価格"),
                           "/P/p/b": product_html("Nothing", "有線", price=""), "/P/p/c": product_html("Priced", "有線", price="3,000円")})
        maker = entry(site, "P")
        self.run_once([maker])
        found = {p["name"]: p for p in self.page([maker])}
        self.assertEqual((found["Open"]["price"], found["Open"]["jpy"]), ("オープン価格", None))
        self.assertEqual((found["Nothing"]["price"], found["Nothing"]["jpy"]), ("価格表示なし", None))
        self.assertEqual(found["Priced"]["jpy"], 3000)
        with store.connect() as conn:
            conn.execute("UPDATE field_news_products SET open_price = NULL WHERE url LIKE '%/b'")
        self.assertEqual({p["name"]: p["price"] for p in self.page([maker])}["Nothing"], "オープン価格")

    def test_discontinued_products_leave_the_page(self):
        site = self.site()
        site.pages["/D/sitemap.xml"] = sitemap(*[site.url(f"/D/p/{i}") for i in range(4)])
        for i, word in enumerate(("生産完了", "生産終了", "生産終了品", "販売終了")):
            site.pages[f"/D/p/{i}"] = product_html(f"D{i} 【{word}】", "有線")
        site.pages["/D/sitemap.xml"] = sitemap(*[site.url(f"/D/p/{i}") for i in range(5)])
        site.pages["/D/p/4"] = product_html("D4", "有線")
        maker = entry(site, "D")
        self.run_once([maker])
        self.assertEqual([p["name"] for p in self.page([maker])], ["D4"])


class FailureTests(Case):
    def test_each_cause_is_handled_by_its_own_alternative(self):
        site = self.site()
        flaky = {"n": 0}

        def once_broken(handler):
            flaky["n"] += 1
            body = product_html("Flaky", "有線").encode() if flaky["n"] > 1 else b"broken"
            handler.send_response(200 if flaky["n"] > 1 else 500)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        site.pages.update({
            "/X/sitemap.xml": sitemap(*[site.url(f"/X/p/{n}") for n in ("good", "gone", "flaky", "nameless", "odd")]),
            "/X/p/good": product_html("Good", "有線"), "/X/p/gone": (404, "gone"), "/X/p/flaky": once_broken,
            "/X/p/nameless": "<html><body><p class='kind'>有線</p></body></html>",
            "/X/p/odd": (200, product_html("Odd", "有線"), {"Content-Type": "text/html; charset=x-no-such-set"})})
        maker = entry(site, "X")
        with patch.object(fn.Browser, "__init__", lambda self, hosts, playwright=None: None), \
                patch.object(fn.Browser, "close", lambda self: None), \
                patch.object(fn.Browser, "read", lambda self, m, url, wait=None: product_html("Browsed " + url.rsplit("/", 1)[-1], "有線")):
            run = self.run_once([maker])
        names = sorted(p["name"] for p in self.page([maker]))
        self.assertEqual(names, ["Browsed nameless", "Browsed odd", "Flaky", "Good"])
        self.assertEqual(len(site.asked("/X/p/flaky")), 2)
        self.assertEqual(run.skipped, {"X": {"gone": 1}})
        self.assertEqual(run.failed, {})

    def test_a_page_that_fails_twice_is_skipped_and_asked_again_by_the_next_run(self):
        site = self.site()
        site.pages.update({"/Y/sitemap.xml": sitemap(site.url("/Y/p/ok"), site.url("/Y/p/bad")),
                           "/Y/p/ok": product_html("Ok", "有線"), "/Y/p/bad": (500, "broken")})
        maker = entry(site, "Y")
        run = self.run_once([maker])
        self.assertEqual(run.skipped, {"Y": {"HTTP 500": 1}})
        self.assertEqual(len(site.asked("/Y/p/bad")), 2)
        self.assertIn("Y: 1 on the page; skipped 1 (1 HTTP 500)", fn.summary([maker], run, self.page([maker])))
        site.pages["/Y/p/bad"] = product_html("Bad", "有線")
        self.run_once([maker], NOW + timedelta(hours=1))
        self.assertEqual(sorted(p["name"] for p in self.page([maker])), ["Bad", "Ok"])

    def test_a_refused_maker_is_not_asked_again_in_the_run(self):
        site = self.site()
        site.pages.update({"/R/sitemap.xml": sitemap(*[site.url(f"/R/p/{i}") for i in range(4)]),
                           **{f"/R/p/{i}": (403, "no") for i in range(4)}, "/Z/sitemap.xml": sitemap(site.url("/Z/p/z")),
                           "/Z/p/z": product_html("Z", "有線")})
        refused, fine = entry(site, "R"), entry(site, "Z")
        run = self.run_once([refused, fine])
        self.assertEqual(len([p for p in site.log if p[1].startswith("/R/p/")]), 1)
        self.assertIn("R", run.failed)
        self.assertEqual([p["name"] for p in self.page([refused, fine])], ["Z"])

    def test_a_gone_page_its_listing_keeps_is_asked_again_only_after_seven_days(self):
        site = self.site()
        site.pages.update({"/G/sitemap.xml": sitemap(site.url("/G/p/a"), site.url("/G/p/b")), "/G/p/a": product_html("A", "有線"),
                           "/G/p/b": (404, "gone")})
        maker = entry(site, "G")
        self.run_once([maker])
        self.run_once([maker], NOW + timedelta(days=6))
        self.assertEqual(len(site.asked("/G/p/b")), 1)
        self.assertEqual(len(site.asked("/G/p/a")), 1)
        self.run_once([maker], NOW + timedelta(days=7, minutes=1))
        self.assertEqual(len(site.asked("/G/p/b")), 2)
        self.assertEqual(len(site.asked("/G/p/a")), 2)

    def test_a_change_in_the_order_of_the_kinds_alone_makes_the_pages_due(self):
        site = self.site()
        site.pages.update({"/K/sitemap.xml": sitemap(site.url("/K/p/k")), "/K/p/k": product_html("K", "有線 ヘッドホン")})
        maker = entry(site, "K", kinds={"有線": "wired", "ヘッドホン": "headphones"})
        self.run_once([maker])
        self.run_once([maker], NOW + timedelta(days=1))
        self.assertEqual((len(site.asked("/K/p/k")), self.rows()[0]["kind"]), (1, "wired"))
        self.run_once([entry(site, "K", kinds={"ヘッドホン": "headphones", "有線": "wired"})], NOW + timedelta(days=2))
        self.assertEqual((len(site.asked("/K/p/k")), self.rows()[0]["kind"]), (2, "headphones"))

    def test_a_rate_that_cannot_be_read_uses_the_last_stored_one(self):
        site = self.site()
        site.pages.update({"/U/sitemap.xml": sitemap(site.url("/U/p/u")), "/U/p/u": product_html("U", "有線", price="$ 24.99")})
        maker = entry(site, "U", currency="USD")
        self.run_once([maker])
        with patch.object(fn, "RATES", site.url("/rate/{}")):
            shown = fn.shown([maker])
        self.assertEqual((shown[0]["price"], shown[0]["jpy"]), ("$24.99", None))
        site.pages["/rate/USD"] = json.dumps([{"rate": 150.0}])
        with patch.object(fn, "RATES", site.url("/rate/{}")):
            self.assertEqual(fn.shown([maker])[0]["jpy"], 3748)
            del site.pages["/rate/USD"]
            self.assertEqual(fn.shown([maker])[0]["jpy"], 3748)


class TimeTests(Case):
    def test_a_run_that_outlasts_its_time_stops_reading_and_still_writes_the_page(self):
        site = self.site()
        site.pages["/H/sitemap.xml"] = sitemap(*[site.url(f"/H/p/{i}") for i in range(30)])
        site.pages.update({f"/H/p/{i}": product_html(f"H{i}", "有線") for i in range(30)})
        maker = entry(site, "H")
        with patch.object(fn, "PAUSE_S", 0.4), patch.object(fn, "RUN_S", 3.0), patch.object(fn, "PLAIN_S", 1.0):
            started = time.monotonic()
            run = self.run_once([maker])
        self.assertLess(time.monotonic() - started, 3.5)
        self.assertGreater(run.read, 0)
        self.assertLess(run.read, 30)
        self.assertEqual(run.read + run.left["pages"], 30)
        self.assertGreater(run.left["pages"], 0)
        self.assertEqual(len(self.page([maker])), run.read)
        with patch.object(fn, "CONFIG", Path(self.tmp.name)):
            (Path(self.tmp.name) / "field_news.json").write_text(json.dumps({"makers": [maker]}))
            shutil.copy(Path(__file__).parents[1] / "src" / "radar" / "tables" / "field_news_fields.json", self.tmp.name)
            (Path(self.tmp.name) / "field_news_speakers.json").write_text(json.dumps({"makers": []}))
            out = Path(self.tmp.name) / "out"
            with patch.object(fn, "rates", return_value={"JPY": 1.0}), patch.object(fn, "RUN_S", 0.0):
                self.assertEqual(fn.run(out, NOW + timedelta(hours=1)), 0)
            self.assertTrue((out / "index.html").exists())

    def test_no_request_begins_that_would_not_fit_in_what_is_left(self):
        site = self.site()
        site.pages["/H/sitemap.xml"] = sitemap(*[site.url(f"/H/p/{i}") for i in range(30)])
        site.pages.update({f"/H/p/{i}": product_html(f"H{i}", "有線") for i in range(30)})
        maker = entry(site, "H")
        with patch.object(fn, "PAUSE_S", 0.3), patch.object(fn, "RUN_S", 3.0), patch.object(fn, "PLAIN_S", 1.0):
            reader = fn.Reader()
            urls = fn.listing(reader, maker)
            try:
                while True:
                    reader.text(urls[0])
            except fn.ReadError as error:
                self.assertEqual(error.kind, fn.TIME)
            self.assertTrue(all(left >= 1.0 for _, left in reader.begun))

    def test_a_server_that_sends_a_few_bytes_at_a_time_is_given_up_at_the_deadline(self):
        def drip(handler):
            handler.send_response(200)
            handler.send_header("Content-Length", "1000")
            handler.end_headers()
            try:
                for _ in range(1000):
                    handler.wfile.write(b"x")
                    handler.wfile.flush()
                    time.sleep(0.25)
            except OSError:
                pass

        site = self.site({"/slow": drip})
        started = time.monotonic()
        with self.assertRaises(fn.ReadError) as raised:
            fn.download(site.url("/slow"), 2.0)
        took = time.monotonic() - started
        self.assertEqual(raised.exception.kind, fn.AGAIN)
        self.assertIn("timeout", raised.exception.why)
        self.assertGreaterEqual(took, 1.9)
        self.assertLess(took, 3.0)
        self.assertEqual(fn.PLAIN_S, 40)
        self.assertEqual(fn.BROWSER_S, 60)

    def test_an_address_written_with_kana_is_asked_percent_encoded(self):
        site = self.site({"/p/%E3%82%A4%E3%83%A4": "x"})
        self.assertEqual(fn.download(site.url("/p/イヤ"))[0], b"x")


    def test_a_redirect_on_a_site_with_its_own_pause_leads_only_where_any_redirect_may(self):
        local = Path(self.tmp.name) / "local.txt"
        local.write_text("LOCAL", encoding="utf-8")

        def to_kana(handler):
            handler.send_response(302)
            handler._headers_buffer.append("Location: /製品\r\n".encode())
            handler.send_header("Content-Length", "0")
            handler.end_headers()

        site = self.site({"/file": (302, b"", {"Location": local.as_uri()}), "/kana": to_kana,
                          "/%E8%A3%BD%E5%93%81": b"moved"})
        reader = fn.Reader([entry(site, pause=0.01)])
        with self.assertRaises(fn.ReadError):
            reader.fetch(site.url("/file"))
        self.assertEqual(reader.fetch(site.url("/kana"))[0], b"moved")

    def test_a_maker_whose_retry_did_not_fit_in_the_time_is_named_with_what_it_met_first(self):
        maker = fn.Maker({"name": "Maker", "kinds": {}}, "headphones")
        errors = [fn.ReadError(fn.AGAIN, "timeout at the site"), fn.ReadError(fn.TIME, "spent")]
        listing_run, pages_run = fn.Run(), fn.Run()
        with patch.object(fn, "listing", side_effect=list(errors)):
            fn.read_listings(fn.Reader([]), [maker], NOW.isoformat(), listing_run)
        with patch.object(fn, "read_product", side_effect=list(errors)):
            fn.read_products(fn.Reader([]), [maker], [(maker, "address")], NOW.isoformat(), pages_run)
        for run in (listing_run, pages_run):
            self.assertIn("timeout at the site", fn.met(run, "Maker"))


class BrowserTests(Case):
    def test_listing_pages_shown_in_the_browser_with_a_further_host_and_nothing_else(self):
        site = self.site()
        port = site.port
        shell = (f"<html><body><div id='cards'></div><script>fetch('http://data.localhost:{port}/B/data.json').then(r => r.json())"
                 f".then(d => {{ document.getElementById('cards').innerHTML = d.map(i => `<a href=\"/B/p/${{i}}\">${{i}}</a>`).join(''); }})"
                 f".catch(() => {{}});</script><script>new Image().src = 'http://spy.localhost:{port}/B/spy.png'; "
                 f"fetch('http://spy.localhost:{port}/B/spy').catch(() => {{}});</script></body></html>")
        site.pages.update({"/B/list": shell, "/B/data.json": (200, json.dumps(["b1", "b2"]), {"Content-Type": "application/json"}),
                           "/B/p/b1": product_html("B1", "有線"), "/B/p/b2": product_html("B2", "有線"), "/B/spy": "spy", "/B/spy.png": "x"})
        maker = {"name": "B", "read": "browser", "hosts": ["data.localhost"],
                 "lists": [{"url": f"http://b.localhost:{port}/B/list", "browser": True, "wait": "a[href]"}],
                 "pages": f"http://b.localhost:{port}/B/p/*",
                 "fields": {"name": "h1", "kind": "p.kind", "price": ["p.price"]}, "kinds": {"有線": "wired"}}
        self.run_once([maker])
        self.assertEqual(sorted(p["name"] for p in self.page([maker])), ["B1", "B2"])
        self.assertTrue(site.asked("/B/data.json"))
        self.assertFalse(site.asked("/B/spy"))
        self.assertFalse(site.asked("/B/spy.png"))
        bare = dict(maker, hosts=[], name="B2")
        reader = fn.Reader()
        try:
            self.assertEqual(fn.list_addresses(reader, bare, bare), [])
        finally:
            reader.close()

    def test_the_browser_loads_no_picture_font_or_media(self):
        site = self.site()
        site.pages.update({"/M/p": ("<html><body><h1>M</h1><img src='/M/a.png'><link rel='preload' as='font' href='/M/f.woff2'>"
                                    "<video src='/M/v.mp4'></video><img src='/M/b.jpg'></body></html>"),
                           "/M/a.png": "x", "/M/f.woff2": "x", "/M/v.mp4": "x", "/M/b.jpg": "x"})
        maker = {"name": "M", "read": "browser", "pages": f"http://m.localhost:{site.port}/M/p"}
        reader = fn.Reader()
        try:
            self.assertIn("<h1>M</h1>", reader.browse(maker, f"http://m.localhost:{site.port}/M/p"))
        finally:
            reader.close()
        self.assertEqual([p for _, p in site.log if p != "/M/p"], [])

    def test_two_makers_shown_in_the_browser_in_one_run_each_get_their_own_browser(self):
        site = self.site({"/T1/p": product_html("T1", "有線"), "/T2/p": product_html("T2", "有線")})
        first = {"name": "T1", "read": "browser", "pages": f"http://t1.localhost:{site.port}/T1/p"}
        second = {"name": "T2", "read": "browser", "pages": f"http://t2.localhost:{site.port}/T2/p"}
        reader = fn.Reader()
        try:
            self.assertIn("<h1>T1</h1>", reader.browse(first, f"http://t1.localhost:{site.port}/T1/p"))
            self.assertIn("<h1>T2</h1>", reader.browse(second, f"http://t2.localhost:{site.port}/T2/p"))
            self.assertIn("<h1>T1</h1>", reader.browse(first, f"http://t1.localhost:{site.port}/T1/p"))
            self.assertEqual(sorted(reader.browsers), ["T1", "T2"])
        finally:
            reader.close()

    def test_a_page_whose_script_never_yields_is_given_up_and_the_next_page_is_read(self):
        looping = "<html><body><h1>L</h1><script>onload = () => setTimeout(() => { for (;;) {} }, 0)</script></body></html>"
        site = self.site({"/L/loop": looping, "/L/p": "<html><body><h1>L</h1></body></html>"})
        maker = {"name": "L", "read": "browser", "pages": f"http://l.localhost:{site.port}/L/*", "fields": {"price": ["p.price"]}}
        reader = fn.Reader()
        faulthandler.dump_traceback_later(90, exit=True)
        try:
            with patch.object(fn, "BROWSER_S", 20), patch.object(fn, "FIELDS_MS", 2000):
                with self.assertRaises(fn.ReadError) as raised:
                    reader.browse(maker, f"http://l.localhost:{site.port}/L/loop")
            self.assertEqual(raised.exception.kind, fn.AGAIN)
            self.assertIn("<h1>L</h1>", reader.browse(maker, f"http://l.localhost:{site.port}/L/p"))
        finally:
            faulthandler.cancel_dump_traceback_later()
            reader.close()

    def test_a_page_that_never_finishes_leaving_is_given_up_after_five_seconds(self):
        site = self.site({"/Q/p": "<html><body><h1>Q</h1></body></html>"})
        browser = fn.Browser(["q.localhost"])
        try:
            real_goto = browser.page.goto
            calls = []

            def goto(url, **kw):
                calls.append((url, kw.get("timeout")))
                if url == "about:blank" and len(calls) == 2:
                    time.sleep(0.05)
                    from playwright.sync_api import TimeoutError as BrowserTimeout
                    raise BrowserTimeout("Timeout exceeded while leaving")
                return real_goto(url, **kw)

            browser.page.goto = goto
            html = browser.read({"name": "Q"}, f"http://q.localhost:{site.port}/Q/p")
            self.assertIn("<h1>Q</h1>", html)
            self.assertEqual(calls[1], ("about:blank", 5000))
            self.assertIn("<h1>Q</h1>", browser.read({"name": "Q"}, f"http://q.localhost:{site.port}/Q/p"))
        finally:
            browser.close()


class DeployTests(unittest.TestCase):
    def test_the_deploy_step_names_wrangler_4(self):
        root = Path(__file__).resolve().parent.parent
        workflow = (root / ".github/workflows/radar.yml").read_text(encoding="utf-8")
        step = workflow[workflow.index("- name: field-news deploy"):]
        step = step[:step.index("\n      #")] if "\n      #" in step else step
        found = re.search(r"wranglerVersion:\s*[\"']?(\d+)", step)
        self.assertTrue(found and int(found.group(1)) >= 4, step)
        config = (root / "deploy/field-news.wrangler.jsonc").read_text(encoding="utf-8")
        self.assertRegex(re.sub(r"//.*", "", config), r'"preview_urls"\s*:\s*false')


class GuideTests(unittest.TestCase):
    MAKERS = ["ASHIDAVOX", "NICEHCK", "Questyle", "Fosi Audio", "ddHiFi", "FOSTEX", "Audeze", "Focal Professional", "RØDE",
              "NOBUNAGA Labs", "Astell&Kern", "Acoustune", "MADOO", "ソニー", "Panasonic", "AVIOT", "radius", "FiiO", "Skullcandy",
              "Denon", "Bowers & Wilkins", "PHILIPS AUDIO", "SHURE", "EDIFIER", "beyerdynamic",
              "em", "愛達声", "COMPLY", "CHORD", "ミミハグ", "iFi audio", "ESOTERIC", "Audioengine", "LINSOUL"]

    def test_the_guide_holds_the_tree_and_every_one_of_the_34_makers(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["field-news", "--guide"]), 0)
        guide = out.getvalue()
        self.assertEqual(len(self.MAKERS), 34)
        for heading in ("Is there a site of the maker", "Where are its product addresses", "How is a product page read",
                        "Where is each field"):
            self.assertIn(heading, guide)
        for name in self.MAKERS:
            self.assertRegex(guide, rf"(?m)^- {re.escape(name)}[ :(]", name)

    def test_every_configured_maker_is_one_of_them_and_the_25_are_configured(self):
        configured = [m["name"] for m in json.loads((Path(fn.CONFIG) / "field_news.json").read_text(encoding="utf-8"))["makers"]]
        self.assertLessEqual(set(self.MAKERS[:25]), set(configured))


if __name__ == "__main__":
    unittest.main()
