# news-brush

## Aim

The field-news page shows the makers that the database holds, not only the
three configured today.

On 2026-12-14 the owner looked at the field-news page, served locally:
「あまりにも私が求めていたものと違うんだよな。企業のを全然集めきれていない気がする。なんなんだこれ」,
then 「dbとして集めていたはずだ,それらを画面にも反映させるideaをしましょう」.
The database the owner asked for on 2026-12-12 is the one of trade-fair
exhibitors: 「展示会出店している企業を集めてdbにしたらいいと思います。特に家電系など」,
then 「使うんだったら一気にとってきてまとめた方が圧倒的にいいはずですよね。いずれ使うんで。そして全カテゴリ」.
Asked whether 「db」 is that exhibitor database, the owner answered
(2026-12-14): 「そうですね。かなりの企業を集めていたはずなのにかなりサイトに載っている数が少ないのはおかしいという指摘です」.

The page is also to reach its Worker: the field-news deploy had never
succeeded until 2026-12-14 (see Preconditions), and the owner had it taken
into this work (2026-12-14, through
the main session): 「いやまあまとめてやってもらいましょう」.

## Repository

~/Projects/jev-radar

## Scope

**Makers**

- The page's makers come from the exhibitor database, first the brands at
  秋のヘッドフォン祭 and ポタフェス that `ranking.json` holds (the owner,
  2026-12-14: 「そうですね。かなりの企業を集めていたはずなのにかなりサイトに載っている数が少ないのはおかしいという指摘です」,
  and, to beginning with those 36: 「はい。」).
- All 34 of the 36 not yet configured are tried. Audio-Technica and final are
  among the 36; Yamaha, configured, is not. For each that the present ways
  cannot read, alternatives are explored to the end (the owner, 2026-12-14:
  「というか全部試して無理ならその代替方法を探り切る、までやりきりたい」).
  - `config/field_news.json` gains an entry for each of the 25 makers that
    Preconditions find readable. Its products are read from the site and
    by the way set out there.
  - The 9 others get no entry. Each is listed in the guide below with every
    way tried and what it met: em and 愛達声 / Adastracoustic (not
    readable); COMPLY, CHORD, ミミハグ, iFi audio, ESOTERIC and Audioengine
    (no headphones or earphones); Linsoul (left out, below).
- Linsoul is left out. It is a Shopify shop of other makers' products, which
  the owner on 2026-12-13 left aside as serving core users only (the owner,
  2026-12-14: 「はい、Linsoulは外して」). A brand it sells is added, if at
  all, as a maker of its own from its own site.
- A maker none of whose products has been read appears nowhere on the page
  (the owner, 2026-12-14, choosing this over a list of the database's
  makers not yet read: 「a」).

**Finding a maker's product addresses**

A maker's entry gives one of the following. Each is used by at least one of
the 25 makers, as Preconditions show.
- A sitemap, as now. It may be one that robots.txt does not name. Several
  page patterns may be given, of which an address must match one.
- A feed (RSS) of the maker's categories, followed page by page.
- Listing pages, read in their own HTML (the owner, 2026-12-14:
  「今の読み方では見つけられないということは回避策が必ずある、載せる方向性で良い。というかページには必ず規則性があると思うんだけど」):
  - their addresses, the shape of the product addresses they link to, and
    optionally the element the links are taken from;
  - pagination, followed until a page adds no new product address.
- Listing pages shown in the browser, with its further hosts.

A maker's stored list of addresses is replaced only by a listing read whole:
every sitemap, feed page and listing page it gives, to its end. A listing
that stops partway (a failure, or the run's time spent) or yields no product
address changes nothing: no address is added, none leaves the page, and a
maker not yet listed stays unlisted, so its first whole listing still marks
its products これまでの製品 (the owner, 2026-12-14, on ChatGPT's review: 「はい」).

A maker whose entry in `config/field_news.json` changes counts its first
whole listing after the change as a first listing: a product address that
listing finds for the first time is これまでの製品, not a product of the
month it was found. Later whole listings with the same entry mark new
addresses as before (the owner, 2026-12-15, on seeing EDIFIER's 44 products
under 2026.12 after its entry was fixed: 「1.」).

**Reading a product page**

- The three ways stay: `page`, `html` and `browser`.
- A maker's entry may name further hosts its pages are shown with, besides
  the maker's own (the owner, 2026-12-14: 「はい。」). No host it does not
  name resolves. Pictures, fonts and media still do not load.
- `page` finds the JSON-LD Product or ProductGroup that has offers: at the
  top level, in `@graph`, or in `WebPage.mainEntity`. Where none has offers,
  the Product that is not inside a review is the product, with no price
  (the owner, 2026-12-14, on ChatGPT's review: 「はい」). For a ProductGroup it takes its first variant's own offers.
  An offer that gives no price but a range (an AggregateOffer with lowPrice
  and highPrice, as WooCommerce writes for a product whose variants differ in
  price; Audeze through Kanjitsu and ddHiFi run WooCommerce) gives its
  lowPrice (the owner, 2026-12-14, on the review: 「ok」). A range for the
  whole ProductGroup is used only where its first variant's own offer gives
  no amount (the owner, 2026-12-14, on ChatGPT's review: 「はい」).
- A page is decoded by the character set its answer, or its own `meta`,
  names. Shift_JIS, by any of its eight labels in the WHATWG Encoding
  Standard (csshiftjis, ms932, ms_kanji, shift-jis, shift_jis, sjis,
  windows-31j, x-sjis), is decoded as cp932, as that standard has browsers
  do, so that characters such as ①, Ⅱ and ㈱ survive; Sony's pages are
  Shift_JIS (the owner, 2026-12-14, on the review: 「ok」; all eight labels,
  on the second review: 「ok」).
- Fields an entry may set, besides those the present `html` way has:
  - the name taken as the model from the title, by a pattern;
  - the picture from an element and attribute, where `og:image` is absent
    or the same on every page;
  - the currency of its prices.
- Readings shared by all makers:
  - The price is the amount after ¥ or ￥, or before 円; for an entry whose
    currency is another, the amount after that currency's sign. Digits
    elsewhere in the text, such as a model name or a JAN code, are not a
    price.
  - オープン価格 and オープンプライス are オープン価格. A text of オープン
    alone, beside a price label, is オープン価格 too.
  - Where a page shows both a ¥ price and オープン価格, the ¥ price is shown,
    as Audio-Technica's store price is. The owner left this choice to
    whichever is easier to read (2026-12-14:
    「めっちゃどっちでもいいな取りやすいのは？」).
  - 生産完了, 生産終了, 生産終了品 and 販売終了 mark a product discontinued.
  - 発売日 is read from `<year>年<month>月<day>日 発売` and 発売時期 as well as
    from 発売日.
- A product whose colours are separate pages is shown once (the owner,
  2026-12-14: 「はい」):
  - Its maker's entry says how colours are grouped: one product per card of
    its listing page (Skullcandy), or the model left once a colour code is
    taken out (PHILIPS AUDIO: TAE2000LB/97 and TAE2000WT/97 are TAE2000).
  - Only the first colour's page is read, and its price and picture are the
    product's.
- Price and 発売日 that a maker gives elsewhere than on the product page are
  read from there (the owner, 2026-12-14: 「はい」):
  - Launch news posts: a maker's entry names its news listing. A post that
    links a product page gives that product's price and 発売日, where the
    product page gives none. Seen at Astell&Kern
    (`https://www.iriver.jp/information/entry_1457.php`: 発売日 2026年9月12日,
    税込462,000円, linking the product page), Acoustune
    (`https://www.acoustune.jp/news/<uuid>`, with a news sitemap: 定価
    オープン, 想定市場価格 ￥198,000(税込), 製品ページ link) and MADOO
    (`https://www.madoo.jp/news/<title>`: 想定市場価格 388,000 円（税込）,
    製品URL link).
  - A shop page: a maker's entry names the link on the product page whose
    target gives the price. FOSTEX's product pages link
    `https://store.fostex.jp/view/item/<n>` or `/shopdetail/<n>/`, whose
    plain HTML gives the price.
  - Where these sources differ, an amount is taken over オープン価格 and over
    no price, wherever each was found, and of several amounts (the product
    page's, a shop page's, a news post's) the lowest is shown. Acoustune's
    product page says オープン and its post ￥198,000, so ¥198,000 is shown
    (the owner, 2026-12-14, on ChatGPT's review: 「安い方とかでいいかな？」).

**What the page shows**

- A product whose maker's page gives no price shows 価格表示なし. It is left
  out of every price range, as an オープン価格 product is (the owner,
  2026-12-14: 「はい」). A product whose page says オープン価格 still shows
  オープン価格.
- Products stored before this change carry no price both when their page
  said オープン価格 and when it gave none. Until its page is read again
  (7 days after its last reading, or later when more than 150 pages wait), such
  a product keeps showing オープン価格, as it does now; only a reading after
  this change makes it 価格表示なし (the owner, 2026-12-14, on the review:
  「ok」).
- The yen rate of each other currency is stored when the run reads it. A run
  that cannot read a rate uses the last one stored; a currency never read
  shows its amount in its own currency and is left out of every price range.
  A failed rate no longer keeps the page from being written (the owner, 2026-12-14, on ChatGPT's review: 「はい」).
- Everything else on the page stays as docs/specs/field-news.md sets it out.

**Failures**

A failure to read is handled by its cause. The cause is named, the
alternatives for it are tried, and only then is the page skipped (the owner,
2026-12-14: 「失敗についてはどういう原因があるかをまず洗い出す、そして代替手段も試す、それでも無理なら飛ばす」;
to this list: 「はい」):
- Refused (HTTP 403, 429, 503): no alternative is tried. The maker is not
  asked again in the run, as now.
- Gone (HTTP 404, 410): the page is skipped, and the maker's other pages are
  read as usual. The address leaves the page once it leaves the listing.
  While the listing keeps it (SHURE's `se215_gen1`), it is asked again 7
  days later, as a page read is, not on the next run (the owner, 2026-12-14, on ChatGPT's review: 「はい」).
- Another answer (other 4xx, 5xx), a timeout, a connection or name error, or
  the browser's navigation interrupted: the page is asked once more later in
  the same run, and skipped if that fails too.
- Read but nothing found (no name), the page's data cannot be parsed, or its
  character set is one Python does not know: a page read from its HTML is
  shown in the browser instead, and skipped if that fails too (the unknown
  character set: the owner, 2026-12-14, on the second review: 「ok」).
- A page skipped for another cause is read again by the next run. The run's summary counts the
  skipped pages by maker and cause.
- Time: all reading of a run (listings, feeds, news posts, shop pages,
  product pages, retries and browser readings) has 20 minutes, inside the
  step's 25. A request is begun only while the longest it may take (40 s
  for a plain request, 60 s for a browser reading) fits in what is left
  (the owner, 2026-12-14, on ChatGPT's review: 「はい」). These bounds hold
  for the whole request (the owner, 2026-12-14, on the third review:
  「ok」):
  - A plain request has a deadline of 40 s over its whole answer, not only
    over each connect and read as urlopen's `timeout` has; past it, it fails
    as a timeout (Another answer, above).
  - A browser reading is 45 s to load the page, 10 s to wait for its fields
    and 5 s to leave it for about:blank, whose `goto` otherwise takes
    Playwright's default of 30 s.

  When the 20 minutes are spent, reading stops, and the page is written
  from everything stored and deployed; what was not read waits for the next
  run. The summary counts what was left for time (the owner, 2026-12-14, on
  the second review: 「ok」).

**The guide**

- The ways of reading are drawn as a decision tree, kept in the repository
  as the guide for whoever adds a maker: which question about a maker's site
  leads to which way of reading (the owner, 2026-12-14:
  「多分ある程度拾い続ければ手段を木のフローにできそうな気がするんだよな」; and, to it being a
  guide, not something the run follows: 「ok」).
- It holds the tree below and, for each of the 34 makers, the branch it took
  or every way tried and what each met. It sits beside the description of
  `config/field_news.json` in `radar/field_news.py`, and is written in
  English.
- The tree, drawn from the 34 makers:
  1. Is there a site of the maker that lists its headphones and earphones?
     Try the maker's Japanese site, then its global site, then its own shop,
     then the Japanese distributor's brand page or shop. None: not readable
     (愛達声 / Adastracoustic). The site lists none: no headphones (COMPLY,
     CHORD, iFi audio, ESOTERIC, Audioengine, ミミハグ).
  2. Where are its product addresses?
     - A sitemap: robots.txt's `Sitemap:` lines, and `/sitemap.xml` and the
       locale's own sitemap, which robots.txt may not name (ソニー, Denon,
       Bowers & Wilkins, SHURE). Several page patterns, where one would take
       other products (SHURE, Bowers & Wilkins).
     - A category feed (FOSTEX).
     - Listing pages in their HTML (PHILIPS AUDIO, EDIFIER, beyerdynamic,
       NICEHCK, Questyle, Acoustune, Audeze, Focal Professional,
       Astell&Kern, NOBUNAGA Labs), pagination followed until it adds
       nothing new.
     - Listing pages shown only in the browser, with further hosts
       (Panasonic).
  3. How is a product page read?
     - Its own HTML holds the fields: `html` (most makers).
     - Its JSON-LD Product holds name, price and currency: `page` (final,
       ddHiFi).
     - Its fields appear only once its script runs: `browser`, with the
       further hosts its data comes from (Audio-Technica, Panasonic, RØDE).
     - Its content is on a hosted builder with no stable selector, even in
       the browser: not readable (em).
  4. Where is each field?
     - Name: an element, or the model taken from the title (PHILIPS AUDIO,
       MADOO, Questyle).
     - Kind: the category label, the breadcrumb, the title, the address's
       category, or the model prefix.
     - Price: the amount after ¥ or before 円; オープン価格 and its spellings;
       none is 価格表示なし. Some makers give it only in a launch news post or
       on a shop subdomain.
     - Discontinued: 生産完了, 生産終了, 生産終了品, 販売終了, or a mark in the
       name.
     - 発売日: the page, the listing card (Panasonic), or the launch news
       post. Many makers give none.
     - Picture: `og:image`, unless it is absent or the site's logo; then an
       element of the page's gallery.
     - Colours: one product per listing card, or the model without its
       colour code.

**Deploy**

- The field-news deploy step names a Wrangler 4 version
  (`wranglerVersion`), so that it does not use the Wrangler 3.90.0 that the
  Pages deploy step before it installed (the owner, 2026-12-14, through the
  main session: 「いやまあまとめてやってもらいましょう」).
- The deploy then succeeds from the scheduled run to the Worker
  `field-news`, which Access already guards. Since the owner gave the API
  token `jev-radar-deploy` the Workers Scripts edit permission, it does with
  Wrangler 3.90.0 (see Preconditions); it is to keep doing so with
  Wrangler 4.
- The root `AGENTS.md` records what no command in the tree can show about
  the Worker (the owner, 2026-12-14, through the main session:
  「2はnewsbrushに対応させるか」):
  - The owner created it in the Cloudflare dashboard on 2026-12-14. It
    answers at `https://field-news.ivymee.workers.dev/`.
  - Cloudflare Access guards it, attached by the owner on 2026-12-14: scope
    All traffic, policy "Cloudflare account" / Allow, a 24-hour session. No
    path through the dashboard is recorded, as the dashboard changes (the
    owner, 2026-12-14, on the review: 「ok」).
  - Zero Trust is on for the account, with the login at
    `throbbing-tooth-ef3a.cloudflareaccess.com`.
  - What shows it: a request without signing in answers 302 to the Access
    login.
  - CI's `CLOUDFLARE_API_TOKEN` is the API token `jev-radar-deploy`. To
    deploy the Worker it needs Account > Workers Scripts > Edit, which the
    owner added on 2026-12-14; run 49229526822 then deployed (the owner,
    2026-12-14: 「残してOK」).

**Decision records**

Each decision of this Spec is recorded as its own unit in
`docs/decisions/units/` with `new_decision.py unit` when the Spec is
adopted, besides the adoption's own unit. The owner wants them to serve when
the work is extended to other fields or sites (2026-12-14:
「こういう意思決定自体が次の別ドメインなどに拡張する時に資産になると思います。なのでどこかに整理しておきたいな」;
to recording them at adoption: 「はい」). The decisions:
- The page's makers come from the exhibitor database, first those at
  秋のヘッドフォン祭 and ポタフェス, and every one of them is tried.
- Linsoul, a shop of other makers' products, is left out.
- A maker none of whose products has been read is not shown.
- A maker whose sitemap holds no product address is read through its
  listing pages.
- A maker's entry may name further hosts its pages are shown with.
- A product without a price on its maker's page shows 価格表示なし and is
  left out of every price range.
- Where both are shown, the ¥ price is taken over オープン価格.
- Colour variants are shown as one product, at the first colour's price.
- Price and 発売日 are also read from launch news posts and shop pages,
  where the product page gives none. Of the amounts found across them, the
  lowest is shown; an amount is taken over オープン価格.
- A failure to read is handled by its cause, as Failures sets out.
- The ways of reading are kept as a decision tree, as a guide for whoever
  adds a maker.
- A product stored before the change with no price keeps showing オープン価格
  until its page is read again.
- An offer giving only a range (AggregateOffer) gives its lowPrice.
- A page named Shift_JIS, by any of its eight labels, is decoded as cp932;
  a character set Python does not know is read in the browser.
- A run's reading has 20 minutes; past them the page is written from what
  is stored, and the rest waits for the next run. A request is begun only
  while its longest wait fits in what is left: 40 s for a whole plain
  request, 60 s for a browser reading.
- A maker's stored addresses are replaced only by a listing read whole.
- A product page whose JSON-LD Product has no offers is read, with no price.
- A ProductGroup gives its first variant's own price; the group's range is
  used only where that gives none.
- A gone page that its listing keeps is asked again after 7 days.
- A rate that cannot be read is taken from the last one stored; a currency
  never read is shown in its own currency.
- The field-news deploy is fixed within this work, and the Worker's Access
  and CI's deploy token are recorded in `AGENTS.md`, without a dashboard
  path.

## Verification

- Test: Over makers' sites generated reproducibly and served locally, the
  run lists on the page every headphone and earphone not marked
  discontinued, exactly once, and no other product. The sites include:
  - a sitemap that robots.txt does not name, and a sitemap with two page
    patterns;
  - a category feed;
  - listing pages whose pagination repeats its last page;
  - listing pages that show their links only in the browser, with a further
    host;
  - JSON-LD Product in `@graph`, in `WebPage.mainEntity`, a ProductGroup with
    variants whose first variant's price is not the group's lowest (the
    first variant's is shown), an AggregateOffer with only lowPrice and
    highPrice (lowPrice is shown), a review block without offers, and a
    Product with no offers beside a review block (shown, 価格表示なし);
  - a Shift_JIS page holding ①, Ⅱ and ㈱, which read as those characters;
  - colours as separate pages, grouped by listing card and by colour code;
  - launch news posts and a shop page that give a price and 発売日 the
    product page lacks, and a product whose page says オープン価格 while its
    post and shop page give two different amounts, which shows the lower.
- Test: A property over many reproducibly generated price texts. A model
  name, a JAN code or other digits beside an amount after ¥ or before 円
  never become the price; the amount does. オープン価格, オープンプライス and
  オープン beside a price label read as オープン価格. A text with neither
  reads as no price.
- Test: A product page that gives no price shows 価格表示なし, and one that
  says オープン価格 shows オープン価格. Both are shown when no price range is
  chosen, and neither is in any price range. A product stored before the
  change with no price shows オープン価格 until its page is read again.
- Test: 生産完了, 生産終了, 生産終了品 and 販売終了 each take a product off the
  page. `<year>年<month>月<day>日 発売` and 発売時期 give its month.
- Test: For each failure cause in Failures, a locally served maker meets it.
  A refused maker is not asked again in the run. A gone page is skipped
  while its maker's other pages are read. A page that fails once and then
  answers is read in the same run. A page read from its HTML with nothing
  found is shown in the browser, and so is a page naming a character set
  Python does not know. A page labelled windows-31j decodes as cp932. The
  run's summary counts the skipped pages by maker and cause.
- Test: A run whose reading outlasts its time stops reading, begins no
  request that would not fit in what is left, still writes `index.html` from
  what is stored, and counts what it left for time.
- Test: A locally served page that sends its answer a few bytes at a time,
  each within urlopen's `timeout`, fails as a timeout 40 s after it was
  asked; a browser page that never finishes leaving is given up after 5 s.
- Test: A maker whose listing stops partway (its second listing page
  failing, or the time spent) or yields no address keeps every product it
  had on the page; a maker first listed partway is not yet listed, and its
  first whole listing marks its products これまでの製品.
- Test: A maker whose entry changes, and whose first whole listing after
  the change finds addresses the earlier entry did not, shows those
  products as これまでの製品; an address first found by a later whole
  listing with the same entry is shown in the month it was found.
- Test: A gone page that its listing keeps is not asked again until 7 days
  later; a page that failed for another cause is asked on the next run.
- Test: A run that cannot read a rate shows the products in that currency
  at the last rate stored, and with none stored, in their own currency and
  in no price range; the page is still written.
- Test: The browser reaches the maker's host and the further hosts its entry
  names, and no other, and loads no picture, font or media.
- Test: The guide holds the tree and, for each of the 34 makers, its branch
  or every way tried and what each met.
- Test: The field-news deploy step names a Wrangler 4 version, and Wrangler
  4, reading `config/field-news.wrangler.jsonc` in a dry run, has its
  Version (preview) URLs off.
- Owner: The owner, signed in through Access, sees the deployed page with the
  makers it lists, and opened without signing in it shows the Access login.

## Preconditions

- Trial, 2026-12-14, on main at 420d49538e41e8d1bab7d396e55b8dca53778df1
  (`trial-check-0001.log`): with the readings, failures, 価格表示なし, further
  hosts, the deploy step's `wranglerVersion: "4"` and the `AGENTS.md` record
  reproduced in `radar/field_news.py`, `radar/store.py` (a column
  `open_price`), `.github/workflows/radar.yml` and `AGENTS.md`, the
  repository's check (`.agent-harness-check`: pytest over `tests/`) passed,
  21 tests. No kept test observes field-news: `tests/` holds
  `test_article_gap_recovery.py`, `test_org_source_coverage.py` and
  `test_site_company.py` only. Not reproduced: listing pages, feeds, colour
  grouping, news posts and shop pages, the 25 makers' entries and the guide.
  The trial ran no live read of any maker.
- Trial, 2026-12-14, on the same main (`trial-check-0002.log`): with a whole
  listing alone replacing a maker's addresses, the 20 minutes and the
  longest wait of each request, a gone page asked again after 7 days, and
  rates stored in a table `field_news_rates` and taken from it when the
  rate service fails, reproduced in `radar/field_news.py` and
  `radar/store.py`, the repository's check passed, 21 tests. On a scratch
  database, a maker whose listing gave no address kept its product listed;
  a USD product showed $24.99 with no yen and no rate stored, and ¥3,748
  with a stored rate of 150, the service failing both times; a run with no
  time left read nothing and counted 1 left for time.
- Trial, 2026-12-14, on main at 9ff8c3eff5a90cba2ae27ed1abcdb1532e80427d
  (`trial-check-0003.log`): with a 40 s deadline over a plain request's
  whole answer and a 5 s `goto("about:blank")` reproduced in
  `radar/field_news.py`, the repository's check passed, 21 tests. A local
  server sending 10 bytes a second was given up 40.2 s after it was asked
  when the answer was read with `read1(65536)`, which returns what has
  come; with `read(65536)`, which waits until that much has come or the
  answer ends, it was given up only after 100.8 s, when the server stopped.
  A normal answer holding ①Ⅱ read whole.
- The field-news page (docs/specs/field-news.md, landed 2026-12-14 as lane
  80644992-1) is built by `python3 -m radar.cli field-news --out DIR`
  (`radar/field_news.py`). It reads the makers named in
  `config/field_news.json`: final (`page`), Audio-Technica (`browser`) and
  Yamaha (`html`).
- Two databases, read 2026-12-14:
  - `state/radar.db`, tables `field_news_makers` and `field_news_products`:
    the product pages of the three configured makers' listings.
  - The trade-fair exhibitor database `fairs.db`, made in the field-news
    investigation. It is now at
    `outputs/removed/t-ah-80644992bec2192ccf9073eed2b72158/_dev/explore/field-news/fairs/fairs.db`,
    and docs/specs/field-news.md still names it at
    `_dev/explore/field-news/fairs/fairs.db`.
    - Table `entry`: IFA Berlin 1,898 exhibitors; HIGH END 476 exhibitors
      and 970 brand rows; 秋のヘッドフォン祭 162 brand rows; ポタフェス 秋葉原
      180 brand rows; CEATEC 395 exhibitors and 398 co-exhibitors;
      FOODEX JAPAN 1,802 exhibitors.
    - Table `site_probe`: 1,832 exhibitor sites.
    - 秋のヘッドフォン祭 and ポタフェス together name 244 distinct brands
      (names compared without case); 180 of them have a website in `entry`.
    - `majors/ranking.json` beside it ranks 682 makers, those whose site the
      probe found products on. 13 are at three of the fairs and 20 at two.
      36 of the 682 are at 秋のヘッドフォン祭 or ポタフェス; 34 of those 36 have
      a sitemap, and 4 carry JSON-LD Product.
- State of `state/radar.db` on this machine before 2026-12-14's catch-up runs:
  - 607 product addresses: Audio-Technica 417, final 177, Yamaha 13.
  - 150 pages read, all by one run on 2026-12-14 03:04 JST: Audio-Technica 68,
    final 69, Yamaha 13. 457 were unread.
  - Of the 150 read, 70 are shown. 46 are marked 生産完了: Audio-Technica 44,
    Yamaha 2. 34 of final's have no kind: ear tips, cables, pads, cases,
    アウトレット品, サポート専用 items, and COTSUBU MK2 and COTSUBU for ASMR
    MK2/3D.
- CI's own copy of the state (the workflow `radar.yml`, all-sources runs) has
  moved further. Its four field-news runs printed:
  - 2026-12-14 01:07 JST: 70 products shown, 457 due pages waiting.
  - 2026-12-14 01:23 JST: 106 shown, 307 waiting.
  - 2026-12-14 10:38 JST: 149 shown, 157 waiting.
  - 2026-12-14 13:55 JST: 180 shown, 7 waiting.
  - All four were on the three makers. Read in the logs of runs 49130395497,
    49131232422, 49191362067 and 49213764096.
- Until 2026-12-14 15:51 JST the field-news deploy step had not deployed:
  - In CI, `wrangler deployments list` answers "No access to the specified
    resource".
  - Run on this machine on 2026-12-14 with Wrangler 4 and the owner's
    login, the same command answers "This Worker does not exist on your
    account. [code: 10007]". The Worker `field-news` has not been created.
  - The step ran Wrangler 3.90.0, already installed on the runner, not
    Wrangler 4, and warned on `preview_urls`: "Unexpected fields found in
    top-level field". In `cloudflare/wrangler-action` v4.1.3
    (`src/wranglerAction.ts`), a Wrangler already installed is used unless
    the input `wranglerVersion` is given. The step before it,
    `cloudflare/wrangler-action@v3` deploying radar's Pages site, installs
    3.90.0.
- Read 2026-12-14 with the Cloudflare CLI `cf` 1.1.0 (npm `cf`, published by
  Cloudflare), logged in by the owner:
  - The account's Workers were `jev-radar-dispatch` and `tokyo-chinese-menus`.
  - The owner then created the Worker `field-news` in the dashboard
    (2026-12-14 14:23 JST, "Automatic deployment on upload"). It answers at
    `https://field-news.ivymee.workers.dev/` with 200 and the text
    `Hello World!`, without Access. `wrangler deployments list` with this
    file now lists that deployment.
  - Listing Access applications answers 403 "access.api.error.not_enabled:
    Access is not enabled". Cloudflare Access (Zero Trust) has not been
    turned on for the account, so no policy can yet be attached to a
    Worker.
  - Wrangler 4's login on this machine has no Access scope; `cf`'s login
    has its own.
  - Access was then turned on and attached to the Worker `field-news`
    (reported by the main session, 2026-12-14: scope all traffic, policy
    "Cloudflare account" Allow, session 24 hours). Read at about 14:55 JST
    without signing in, `https://field-news.ivymee.workers.dev/` answers 302
    to the Access login at `throbbing-tooth-ef3a.cloudflareaccess.com`, and
    the version's address `https://f72e99b7-field-news.ivymee.workers.dev/`
    answers 404.
  - The main session re-enabled the workflow `radar.yml`, which had been
    disabled by hand earlier that day.
  - A run of `radar.yml` dispatched with cadence all at the owner's word
    (2026-12-14 15:29 JST, run 49227460392, success) built the page with 181
    products of the 3 makers. Its deploy step, against the existing Worker,
    still answered "No access to the specified resource" to `wrangler
    deployments list`, with Wrangler 3.90.0. `CLOUDFLARE_API_TOKEN` therefore
    cannot reach the Worker: it lacks the Workers Scripts permission (the
    Editor role on Workers) on the account.
  - Listing the account's and the user's API tokens (`cf accounts tokens
    list`, `cf user tokens list`) answers 403 "[9109] Unauthorized to access
    requested resource" to this login. What `CLOUDFLARE_API_TOKEN` may do is
    seen first when CI's `wrangler deployments list` runs against an
    existing Worker `field-news`.
  - The owner then gave the API token `jev-radar-deploy` the permission
    Account > Workers Scripts > Edit in the dashboard (2026-12-14, 「更新しました」).
    A run of `radar.yml` dispatched with cadence all right after (2026-12-14
    15:45 JST, run 49229526822, success) deployed: its deploy step, still
    with Wrangler 3.90.0 and the same `preview_urls` warning, uploaded the
    page, "Deployed field-news triggers" to
    `https://field-news.ivymee.workers.dev`, Current Version ID
    `94a71ac8-24f4-48f5-a492-b5d0ac685774`. So `CLOUDFLARE_API_TOKEN` is, or
    carries the same permissions as, `jev-radar-deploy`.
  - Read at 15:53 JST without signing in, the Worker still answers 302 to
    the Access login, and the version's address
    `https://94a71ac8-field-news.ivymee.workers.dev/` answers 404.
- The 34 of the 36 not yet configured, read 2026-12-14 by
  `_dev/explore/news-brush/probe/probe.py`. It read robots.txt, at most eight
  sitemaps and two product-like pages per maker, one request at a time, 3 s
  apart. The answers are in `probe/cache/` and the results in `probe/probe.json`.
  - Product addresses in the sitemap, and a price or オープン価格 in the
    page's own HTML: FiiO (`fiio.jp/products/`, 生産完了 seen), AVIOT
    (`aviot.jp/product/`), radius (`radius.co.jp/products/`), Skullcandy
    (`skullcandy.jp/view/item/`, no `og:image`), CHORD
    (`chordelectronics-mobile.jp/products/`).
  - Product addresses in the sitemap, and a JSON-LD Product with a price in
    USD: Fosi Audio, Linsoul and iFi audio (Shopify stores), and ddHiFi.
  - Product addresses in the sitemap, but no price in the page's own HTML:
    EDIFIER (global site), beyerdynamic, MADOO, em, FOSTEX, ESOTERIC.
  - No product address in the sitemaps read (corrected below for ソニー,
    Denon, Bowers & Wilkins and SHURE: the probe read other locales'
    sitemaps, or the one robots.txt names, and stopped): Audeze, Denon, Bowers &
    Wilkins, Astell&Kern, Questyle, NOBUNAGA Labs, Audioengine, Panasonic,
    NICEHCK, SHURE, Acoustune, Focal Professional, RØDE, ソニー, ASHIDAVOX,
    PHILIPS AUDIO, COMPLY, ミミハグ, 愛達声 / Adastracoustic. All 19 start pages
    answered 200.
  - Several of the 34 mainly make amplifiers, players, cables, ear tips or
    microphones rather than headphones: ESOTERIC, CHORD, iFi audio, Fosi
    Audio, ddHiFi, Questyle, Astell&Kern, NOBUNAGA Labs, Audioengine,
    COMPLY and RØDE. Linsoul is a shop that sells other makers' products.
- Listing pages of majors, read 2026-12-14 by `probe/probe2.py` and
  `probe/probe3.py`, one request at a time, 3 s apart. The results are in
  `probe/probe2.json` and `probe/probe3.json`. Product addresses linked from
  one or two listing pages, then one product page read in its own HTML:
  - ソニー: `https://www.sony.jp/headphone/` links 12 product pages at
    `https://www.sony.jp/headphone/products/<model>/`. WF-1000XM6's page
    gives オープン価格 and 35,640 円 in its HTML, but no JSON-LD.
  - SHURE: `/ja-JP/products/headphones` and `/ja-JP/products/earphones` link
    38 product pages. JSON-LD Product without a price.
  - Denon: `/ja-jp/category/shop-all-headphones/` links 28 `/ja-jp/product/…html`
    pages; the one read was a sound bar. JSON-LD Product without a price.
  - Bowers & Wilkins: `/ja-jp/category/headphones/` links 13. JSON-LD Product
    without a price.
  - PHILIPS AUDIO: `/c-m-so/headphones/latest` links 38 `/c-p/<SKU>/…` pages.
    JSON-LD Product without a price.
  - beyerdynamic: `/product_category/headphone` links 102 `/product/…` pages.
    No price in the HTML.
  - EDIFIER (Japan): the true-wireless and over-ear category pages link 37
    `/int/jp/p/<category>/<model>` pages. The price (¥) is in the HTML.
  - Acoustune: `/product` links 12. No price, and the page title does not
    name the model.
  - Panasonic: `https://panasonic.jp/headphone/products.html` links no
    `/headphone/products/…html` address in its HTML.
- The same makers' pages shown in a headless Chromium as the `browser` way
  shows them (`probe/render.py`, `probe/render.json`, 2026-12-14). No host but
  the maker's resolved, no picture, font or media loaded, and each page was
  given 6 s after load:
  - No price showed on SHURE (SRH1540), Bowers & Wilkins (Px7 S3), PHILIPS
    AUDIO (TAE2000LB/97) or beyerdynamic (AMIRON 300). Each page asked other
    hosts that did not resolve. SHURE's included `products.shureweb.eu` and
    `cart.shureweb.eu`, and Bowers & Wilkins's included a payment provider's
    test host.
  - Acoustune's page is built by Wix from other hosts (`static.parastorage.com`,
    `static.wixstatic.com`). It asked its own host twice and showed only the
    heading PRODUCT.
  - Denon's `/ja-jp/category/shop-all-headphones/` showed 11 headphone product
    addresses, `/ja-jp/product/over-ear-headphones/<model>/<SKU>.html` among
    them.
  - Panasonic's `headphone/products.html` showed one product address. It
    asked `ec-plus.panasonic.jp` and an Adobe I/O host, which did not resolve.
- The catch-up of this machine's `state/radar.db`, 2026-12-14 13:59 to 14:35
  JST, ran `python3 -m radar.cli field-news --out out/field-news` four times
  (log `catchup.log`). Every listed page has now been read. The page lists 181
  products: Audio-Technica 90, final 80, Yamaha 11. Copies kept from before:
  `page-70-20261214.html` and `radar-before-catchup.db`.
  - In the first run, Audio-Technica's reading ended after a page's own
    navigation interrupted the browser's return to `about:blank`
    ("Navigation to \"about:blank\" is interrupted by another navigation to
    …/product/ATH-CK30LG"). That one error stopped the maker for the run, as
    `radar/field_news.py` does on any error.
- Failures seen while reading makers, 2026-12-12 to 2026-12-14 (survey.md,
  `probe/`, `catchup.log`):
  - Refusals: JBL answered 403 to its home page, Victor 403 to robots.txt,
    Technics and Sennheiser 403. Shopify answered 429 to this machine's reads
    of `/products.json` and `/products/<handle>.js`. empireears.com answered 402.
  - Missing addresses: iriver.jp's `sitemap.xml` answered 404, and an asset
    of PHILIPS's sitemap answered 412.
  - Content on other hosts: Wix (Acoustune), Panasonic's product list, and
    SHURE's price.
  - Script-only content: Audio-Technica's price and 生産完了.
  - Browser: Audio-Technica's navigation interrupted (`catchup.log`, run 1),
    and pages that never went quiet when requests were routed through
    Playwright (timeout at 45 s).
  - Decoding: Sony's Shift_JIS product page was not decoded by the 2026-12-13
    probe.
  - In `radar/field_news.py`, a product page whose `var meta` data does not
    parse raises out of `read_ld` (`json.JSONDecoder().raw_decode`). That
    error then ends the maker's reading for the run, as any error does.
- Per-maker reading plans, measured 2026-12-14 under `probe/plan/BRIEF.md`.
  Of the 34: 25 readable, with about 870 product addresses (discontinued
  ones included); 2 not readable (em, 愛達声 / Adastracoustic); 6 with no
  headphones or earphones; and Linsoul, a shop. One file per maker is in
  `probe/plan/`, and the scripts are in `probe/plan/scripts/`.
  - Readable:
    - ASHIDAVOX: from the sitemap of its shop `ashidavox.shop`, with `html`;
      8 products. `ashidavox.com` now leads to an unrelated gambling site.
    - NICEHCK: from the listing page `https://nicehck.jp/earphones/`; 12
      wired earphones, no price, no `og:image`.
    - Questyle: from the listing page `https://questyle.jp/questyle-earphone/`;
      2 earphones, no price. Its global Shopify store gives USD prices.
    - Fosi Audio: from `https://fosiaudio.co.jp`'s sitemap, with `html`; 2
      products in JPY. Its global store has 3, in USD.
    - ddHiFi: from `https://www.ddhifi.com/en/`, with `page`; 6 wired IEMs,
      in USD. JSON-LD in `@graph`, no `og:image`.
    - FOSTEX: from its category RSS feeds
      (`/product_category/headphone/feed/?paged=N`,
      `/product_category/earphones/feed/`), with `html`; 75 products
      (60 headphones, 15 earphones). Current models' prices only on
      `store.fostex.jp`.
    - Audeze: from the distributor's brand page
      `kanjitsu.com/product-brand/audeze/`, with `html`; 20 products, price
      オープン, no `og:image`. `audeze.com` (Shopify) gives USD prices.
    - Focal Professional: from `minet.jp/brand/focal/top/` (`#headphones`),
      with `html`; 3 headphones. A 税込 amount is in the HTML but hidden by
      CSS behind オープンプライス. `[生産完了]` is in the h1.
    - RØDE: only through the distributor's shop
      `brand.ginichi.site/brand/7073/<id>`; 4 models. The price shows in the
      browser. Without it, price, `release_dt` and category are in the page's
      embedded Next.js data. One listing page shown in the browser asked the
      site 66 times.
    - NOBUNAGA Labs: from the maker's shop `wisetechdirect.jp/categories/5185008`
      (`h3.item__title`, `span.item__price`, `og:image`); 4 items.
    - Astell&Kern: from `iriver.jp/products/` (`#b_2`), with `html`; 4 IEMs.
    - Acoustune: plain HTML after all, product pages at the root (`/<slug>`;
      `/product/<slug>` answers with the listing); 14 current and 8
      discontinued on the first of 3 listing pages.
    - MADOO: from `pages-sitemap.xml` (`https://www.madoo.jp/product/*`), with
      `html`; 9 wired earphones, model name from the title.
    - ソニー: from `https://www.sony.jp/sitemap.xml`, which robots.txt does not
      name (its only `Sitemap:` line is an HTML page), pages
      `https://www.sony.jp/headphone/products/*`, with `html`; 93
      headphones and earphones of 118 addresses. Name in
      `h1.CategoryNav__PdpHeaderTitleName`, 生産完了 in `.DisplayReleaseDate`,
      no 発売日. Accessories (MUC-, HAC-, EP-) are to be skipped.
    - Panasonic: from `https://panasonic.jp/headphone/products.html`, shown in
      the browser with the further host
      `1006091-adobeiopisc.adobeioruntime.net` (its product data), as are its
      product pages; 8 Panasonic products of 13 addresses. The other 5
      (EAH-) redirect to `jp.technics.com`. It writes 生産終了, and 発売日 is
      only on the listing cards.
    - AVIOT: from its WordPress sitemap, with `html`; 110 of 121. `og:image`
      is the site logo. The price text puts the model before the amount, so
      the present parser reads `WA-Q1 ¥10,890` as 1.0.
    - radius: from its sitemap, with `html`; 41 earphones of 68. `og:image` is
      the site logo. Dates are written `2023年6月23日 発売`, which
      `release_of` misses. The spec table says オープン価格 while the main
      block shows a ¥ price.
    - FiiO: `fiio.jp` (the importer's STUDIO site, generated class names);
      29 headphones and earphones of 133. Kind from the 商品ジャンル column of
      the first table. 販売終了 and 発売時期 are not recognised. One
      `og:image` for the whole site. The present parser would read a JAN
      code, or a digit of the model name, as the price.
    - Skullcandy: from its sitemap (robots.txt 404); 184 headphone and
      earphone colour addresses, each colour its own address. No
      `og:image`, no 発売日. SOLD OUT means out of stock, not discontinued.
    - Denon: from `https://www.denon.com/ja-jp/sitemap_0.xml`, pages
      `https://www.denon.com/ja-jp/product/*/*/AH*.html`, with `html`; 68
      (11 current, 57 生産終了). No price.
    - Bowers & Wilkins: from `https://www.bowerswilkins.com/ja-jp/sitemap_0.xml`
      (two page patterns: over-ear-headphones, wireless-earbuds), with
      `html`; 9. No price.
    - PHILIPS AUDIO: from the listing pages `/c-m-so/headphones/latest?page=N`
      (3 pages, plain HTML), with `html`; 31 entries, about 26 models
      (colours apart). Names are generic, so the model comes from the title.
      No price.
    - SHURE: from its ja-JP sitemap index (two page patterns: headphones,
      earphones; one pattern alone would take about 150 microphone pages),
      with `html`; 34 live (16 current, 18 生産終了). `se215_gen1` in the
      sitemap answers 404. No price, even shown in the browser with four
      further hosts.
    - EDIFIER: from 5 listing pages `/jp/product-category/…` (no Japanese
      sitemap), with `html`; 45, ¥ on 17.
    - beyerdynamic: from 4 listing pages
      `/product_category/h-operating-{open,semi-open,close,in-ear}/`, with
      `html`; 56. `og:image` is the logo; the picture is the first
      `ul.single-gallery img` (`data-src`). Its `rel=next` pages repeat the
      same cards. No price.
    - Denon and Bowers & Wilkins put the JSON-LD Product inside
      `WebPage.mainEntity`. None of these six shows 発売日.
    - For Astell&Kern, Acoustune and MADOO, price and 発売日 appear only in the
      launch news post that links to the product page.
    - Focal, Audeze, Astell&Kern and NOBUNAGA (on `wisetech.co.jp`) have no
      `og:image`.
  - Not readable:
    - em: 2 products on Studio.Design pages. They show content only with
      `storage.googleapis.com` allowed, and even then have no price, no
      product picture and no selector that finds the name on more than one
      page.
    - 愛達声 / Adastracoustic: no site found.
  - No headphones or earphones: COMPLY (ear tips), CHORD (DACs), ミミハグ
    (e☆イヤホン's ear-health page), iFi audio (0 of 73 products), ESOTERIC
    (0 of 299; listed at ヘッドフォン祭 as TEAC / ESOTERIC. TEAC, read
    2026-12-14 at the owner's word: robots.txt allows all but login pages;
    `https://teac.jp/sitemap.xml` holds 181 product names under
    `/jp/product/`, of which one is a headphone, HP-F200, a bone-conduction
    headphone whose page says この製品は生産完了になりました; the category
    `speakers_headphones` links headphone amplifiers, players and turntables
    only. So TEAC has no headphone or earphone on sale), Audioengine (none among its distributor's 22 products;
    `audioengine.com` answered 403).
  - Linsoul is a shop: about 379 headphones and earphones in its sitemap,
    nearly all of other makers (its own brand: one earphone).
  - What the reader as it stands misses, seen on these sites:
    - `read_ld` keeps the last JSON-LD Product. On the Shopify pages read,
      that is a review widget's block without offers. It also ignores
      ProductGroup and `@graph`, so no price is read.
    - Discontinued is written 生産終了 or 生産終了品 (ASHIDAVOX, FOSTEX), not
      only 生産完了. FOSTEX also writes オープンプライス.
    - The `html` way labels every price JPY, which is wrong on sites in USD,
      GBP or CNY.
    - `price_of` takes the first digits of the text, so a model name or a JAN
      code before the amount is read as the price (AVIOT, FiiO).
    - `release_of` misses `<date> 発売` and 発売時期 (radius, FiiO).
    - Many sites have no `og:image`, or one for the whole site
      (AVIOT, radius, FiiO, Skullcandy, Focal, Audeze, Astell&Kern, NOBUNAGA,
      NICEHCK, ddHiFi), so the picture needs its own source.
- The earlier Shopify page (field-news.v2-shop.md, 2026-12-12) showed 19
  makers. The owner then turned from Shopify-only makers to the majors:
  「むしろちゃんとページがしっかりしている大手から収集を始めるべきだと」.
- Of the majors read on 2026-12-13 (survey.md, "Candidate makers' listings
  and product pages"):
  - beyerdynamic, Astell&Kern, FOSTEX, FiiO, Panasonic, Skullcandy and Sony
    had no product addresses in the sitemaps read.
  - Denon and Bowers & Wilkins carry JSON-LD Product with a price.
  - JBL and Victor answered 403.

## Constraints

- The worker completes the work in the lane's worktree within the lane
  contract. The owner decides irreversible operations, and the farm merges the
  finished lane's PR.
- What can be measured now is measured now, not left for later. When a
  measurement needs the owner's action, everything that action makes
  measurable is measured once the owner has taken it.
- The Spec writes no illustrative example: no made-up value, path, name or
  text that stands for a kind of thing.
- A worker's edits to the adopted Spec are limited to its Execution notes.
- Every repository the work touches, whether it is done in, changes or
  reads it, the repository of the lane's own worktree included and a
  repository the work itself creates excluded, is taken to hold everything the
  latest `scripts/setup_repo.py` on agent-harness's main sets up in it,
  without this work's own change to it. What a repository has since
  written into a file that `setup_repo.py` only creates is part of the
  rest of its content. This is taken as given: an
  investigation does not confirm it, and a difference from it that an
  investigation or a bare check sees is not raised. A lane that cannot
  finish because of such a difference reports that as it reports any
  other reason it cannot finish. The work does not handle any way a
  repository differs from it, whatever the cause. This item does not
  bind what the work's own Scope sets out to change. What the hosting
  service holds or allows, and the rest of a repository's content, are
  not covered by this item.

## Non-goals

- Reading robots.txt on each run. The makers' robots.txt were read when
  their reading was planned, and none forbade the pages to be read; they are
  not expected to change often (the owner, 2026-12-14, on ChatGPT's review:
  「そんな頻繁にrobottxtが増えるとかはなさそうだから対応なしでいいや」).
- Makers of the exhibitor database beyond the 36 that `ranking.json` holds
  at 秋のヘッドフォン祭 and ポタフェス, until each is added.
- Brands sold by shops (Linsoul) rather than read from their own sites.
- Technics, whose EAH- pages Panasonic's listing redirects to
  `jp.technics.com`.
- A list on the page of makers not yet read.
- Making the run choose a way of reading by itself: the tree is a guide.
- Changes to the page's layout, narrowing or figures, apart from 価格表示なし.
- Stock.

## Execution notes

2026-12-14, lane 6ce3555e-1, round 1.

- Built: `radar/field_news.py` (listings by sitemap, feed and listing page; the readings `page`, `html` and
  `browser`; the failure causes, the 20-minute budget and the per-request deadlines; news posts and shop
  pages; the guide in its docstring), `radar/store.py` (columns `open_price`, `shop_price`, `shop_open`, the
  tables `field_news_posts` and `field_news_rates`, and an `ALTER TABLE` for the three columns on a database
  made before), `config/field_news.json` with the 25 makers beside final, Audio-Technica and Yamaha,
  `.github/workflows/radar.yml` (`wranglerVersion: "4"` on the field-news deploy step), `AGENTS.md`
  (the Worker, Access and token facts, no dashboard path) and `tests/test_field_news.py` with its lines in
  `tests/EVIDENCE.jsonl`.
- Choices the Spec leaves open:
  - A 404 or 410 on a feed or listing page after the first ends that listing's pagination, as an empty
    page does (beyerdynamic's `/page/2/` is 404 for a small category). A listing that meets another
    answer is listed once more, whole, after the other makers' listings; failing again, it changes
    nothing, and the next run lists it again. Its maker's due product pages are still read.
  - A shop page that fails is its product's failure: refused stops the maker, another answer asks the
    product once more, and a product skipped so is not stored, keeping what was read of it before until
    the next run reads it and its shop page again. A gone shop page leaves the product without a shop
    price.
  - `*` in `pages`, `sitemaps` and a listing's `pages` stands for one or more characters other than `/`.
    The entry keys added for what the 25 sites needed are `exclude`, `between` (the links between two
    anchors), `cards` (the first link of each card), `within`, `wait`, `colours`, `skip`, `hosts`, `shop`,
    `news`, a picture's `match`, and `alias` in `news`; all are described in the module's docstring.
  - A picture may be a list of readings, the first that gives an address winning, and a `srcset` gives its
    first address (AVIOT's pages are hand-built, and their `og:image` is the site's logo).
  - A news post gives its price and 発売日 to a product only where its body links exactly one of the maker's
    product pages. At most 60 posts not yet read are read for a maker a run, taken from the makers in turn
    so that Astell&Kern's 800 posts do not keep MADOO's 17 from being read.
  - Picture addresses on an https page that name http are upgraded to https; a `data:` picture is not a
    picture.
  - Panasonic's listing card carries a 発売日 that is not read; its product page has none.
  - Skullcandy's Dime 360 and Smokin' Buds 360 pages carry no type line, so their kind is unknown and they
    are not shown.
- Found by the live run and not by the local suites or by reading the probe's cached pages (each fixed, the
  first with a test):
  - A second maker's browser in one run failed with "Playwright Sync API inside the asyncio loop"
    (Audio-Technica's pages and RØDE's listing in the first run), because each browser started its own
    Playwright in the same thread. A run now shares one.
  - EDIFIER's live listing pages link a product as `/jp/p/...` and put links to other products in their
    menu; the cached pages had `/int/jp/p/...` only. The entry names both shapes and takes the links from the
    product block.
  - MADOO's launch news posts live under `/news01/`, not `/news/`, and write a product's address without
    `/product/`; Acoustune's posts link every product in their menu, so their links are taken from the
    post's own block.
  - Audeze's two electrostatic models have no スタイル line, and a browser's `net::ERR_*` is now the cause
    named in the summary instead of "Error".
- Wrangler 4.173.1's dry run prints no Version (preview) URLs line. The evidence for the Spec's item is
  `unstable_readConfig` of `config/field-news.wrangler.jsonc`, which returns `preview_urls = false`, with no
  "unexpected field" warning.
- Premises that turned out wrong:
  - The Spec's decisions are said to have units, but only the adoption unit `d-ah-20261214-164339` exists
    for this Spec; the decisions it states (the owner's words quoted in it) have none of their own. Left for
    the controller; none recorded here.
  - The worktree has no `scripts/`, so `todo_v3.py` was not available; none was needed.
- Measured, end to end (`python3 -m radar.cli field-news --out DIR` from the lane's worktree, live, from an empty
  state, 2026-12-14 17:13 to 22:40 JST): 16 runs, the first 12 read the product pages (each run lists every maker
  first, about 8 minutes, then reads at most 150 pages, so 142, 147, ... 24 pages a run) until 0 due pages
  waited; the later four re-read AVIOT's pages for its pictures and read the news posts. 1,611 pages were
  listed (the 25 makers 1,004, final 177, Audio-Technica 417, Yamaha 13); 1,601 were read or gone and 10 were
  skipped with a cause. The page lists 709 products of the 28 makers. Per maker of the 25, with the pages
  listed, the products on the page and the pages skipped:

  | maker | pages listed | on the page | skipped, why |
  | --- | --- | --- | --- |
  | ASHIDAVOX | 44 | 16 | none |
  | NICEHCK | 12 | 12 | none |
  | Questyle | 3 | 2 | none |
  | Fosi Audio | 41 | 2 | none |
  | ddHiFi | 26 | 6 | none |
  | FOSTEX | 75 | 20 | none (15 of the shop pages it links are gone: 404) |
  | Audeze | 25 | 13 | none |
  | Focal Professional | 3 | 3 | none |
  | Astell&Kern | 4 | 4 | none |
  | MADOO | 11 | 9 | none |
  | ソニー | 118 | 38 | none |
  | AVIOT | 121 | 99 | 7: 6 `net::ERR_NAME_NOT_RESOLVED` (the page redirects to shop.aviot.jp or another host the browser may not reach, after its HTML held no name), 1 nothing found |
  | radius | 68 | 40 | 3: nothing found (a page of another template: no `h1` text, only a title) |
  | FiiO | 133 | 39 | none |
  | Skullcandy | 36 | 34 | none |
  | Denon | 68 | 11 | none |
  | Bowers & Wilkins | 9 | 9 | none |
  | PHILIPS AUDIO | 26 | 26 | none |
  | SHURE | 36 | 16 | 1 gone (404) |
  | EDIFIER | 45 | 45 | none |
  | beyerdynamic | 56 | 56 | none |
  | Acoustune | 20 | 14 | 1 gone (404) |
  | Panasonic | 8 | 8 | none |
  | NOBUNAGA Labs | 12 | 2 | none |
  | RØDE | 4 | 3 | none |

  The listed pages that are not on the page are discontinued products (Denon 53 of 64, ソニー 55 of 93),
  accessories whose kind matches none (cables, ear tips, amplifiers, chargers) and products named by `skip`.
  Of the 709 products, 396 show a price, 64 オープン価格 and 249 価格表示なし. AVIOT's pictures are found on 22 of its 99
  products (the pages name theirs in many ways; the others show no picture).
  The news posts read: Astell&Kern 601 of its 800 (60 a run), Acoustune 78, MADOO 17; they gave a price or a
  発売日 to 16, 20 and 5 products.

2026-12-14, lane 6ce3555e-1, fixing review, round 1.

- Fixed where the code disagreed with Failures: listings, news listings and news posts that met another
  answer were not asked once more in the run; a listing not read whole kept its maker's due product pages
  from being read, although only a refused maker is not asked again; a shop page's failure overwrote the
  product's stored shop price with none and left the shop page unasked for 7 days, and a refused shop page
  did not stop the maker; a gone page left the page at once instead of once its address left the listing.
  Each was reproduced first by a disposable test under `_dev/explore/`.
- Dropped `links_of`'s `keep_query`, which no entry sets, and `paged`'s `ends_on_gone`, which every caller
  set.
- Wrangler 4.173.1's `deploy --dry-run` of `config/field-news.wrangler.jsonc` read the file with no
  warning.

2026-12-14, lane 6ce3555e-1, fixing review, round 2.

- The acceptance failed on the comment gate (`scripts/comment_gate.py` of agent-harness, landed on its main
  2026-12-14 23:07 JST, after round 1), which refuses every comment and docstring a change adds. The lane's
  added comments and docstrings in `radar/field_news.py`, `radar/store.py` and `tests/test_field_news.py`
  are gone. The module docstring, which held the description of `config/field_news.json` and the guide,
  is now the text `GUIDE` in `radar/field_news.py`, after the imports, printed by `python3 -m radar.cli
  field-news --guide`; the guide's test reads it from that command. The entries above that say the guide and
  the entry keys are in the module's docstring now mean that text.

2026-12-15, lane 6ce3555e-1, fixing review, round 3.

- The amendment a20187a7d5cd (the owner's 「削っていいや」, unit `d-ah-20261214-235019`) took out the live
  end-to-end `Test:` item. No test, evidence line or code of the lane rested on that item alone, so the
  work meets the amended Spec without a change. The live run's per-maker table above stays as a record of
  what was measured, not as evidence for a `Test:` item.
- The premise above that only the adoption unit exists for this Spec no longer holds: 22 units,
  `d-ah-20261214-164558` to `d-ah-20261214-165320`, were recorded on main and reached the lane with the merge
  d720d83.
- Dropped `price_of`, the base's price reader, which the change had replaced by `price_text` and
  `read_prices` and which only one test line still called, repeating the line before it.

2026-12-15, lane 6ce3555e-1, fixing review, round 4.

- The amendment de197dc (the owner's 「1.」, unit `d-ah-20261215-002951`): `field_news_makers` gains a column
  `entry`, the maker's entry in `config/field_news.json` as of its last whole listing (sorted keys). A whole
  listing whose maker's stored entry differs from the configured one is a first listing; the addresses it finds
  for the first time are これまでの製品, and those already stored keep their month. A maker stored before the
  column has no entry: its next whole listing records it and is not a first listing, so final's,
  Audio-Technica's and Yamaha's new addresses in CI's state keep their month (their entries are unchanged
  from main's). The `GUIDE` text says so. Lane tests t01 to t14 pass, t08 and t14 among them.
- Products already stored keep the month they were stored with: EDIFIER's 44 under 2026.12 in this machine's
  `state/radar.db` stay so until their rows are marked again or the database is rebuilt; the change acts on
  listings from now on.
