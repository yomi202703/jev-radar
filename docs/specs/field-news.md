# field-news

## Aim

A page that shows, month by month, the headphones and earphones of major
makers that exhibit at trade fairs, as a shop's list page shows them:
picture, name, maker and price. The makers come from the investigation's
database of trade-fair exhibitors; each maker's products are read from its
own site. It is kept up to date by jev-radar's own scheduled runs and served
from Cloudflare Workers to the people the owner allows.

The investigation began as a news tab (`field-news.v1-news-tab.md`), turned
to products from makers' Shopify stores (`field-news.v2-shop.md`) and then to
PR TIMES releases (`field-news.v3-releases.md`). On 2026-12-13 the owner,
shown the release page, asked what had become of the exhibitor database:
「私は、商品を全部みる画面が欲しいっていったんだけど。」 Asked whether the
page is to show every product of the database's makers, by category, the
owner answered 「OK.　画面は以前使っていたものと全く同じで良いです。」, and
then: 「そこまで網羅性にこだわる必要はまあない気がしますよ。shopifyしかないってことはコアなユーザーしかいないということですよね？そこまで追う必要はないと感じました。むしろちゃんとページがしっかりしている大手から収集を始めるべきだと」.

## Scope

- The screen is the one of `field-news.v2-shop.md`, laid out as
  `_dev/explore/references/field-news-grid.png` (the owner, 2026-12-13:
  「画面は以前使っていたものと全く同じで良いです。」):
  - Products are grouped by month, newest month first. Each month has a
    heading (year.month) with its product count, and its products in a grid,
    newest first.
  - A product shows its picture, name, maker and price. A price in another
    currency also shows its yen equivalent at the day's ECB rate from
    Frankfurter's v2 API, ECB provider
    (`https://api.frankfurter.dev/v2/providers/ecb/rates`).
  - The picture is the maker's own, shown from the maker's server; no copy
    of it is stored or deployed. Clicking the picture opens the product's
    page on the maker's site in a new tab.
  - The page narrows by kind (all, wired earphones, wireless earphones,
    headphones; one at a time) and by a price range, and its figures
    (products, makers, period) follow what is shown.
- A product's month is the month of its release date where the maker's page
  gives one. Otherwise it is the month of the day (Japan time) a run first
  found the product. Products without a release date that were found on the
  first run that read their maker's listing (the products whose addresses
  were in that listing) are shown last, under one heading
  これまでの製品 with their count, instead of under a month (the owner,
  2026-12-13, to this rule: 「OK」).
- A product without a price on the maker's page, or whose page says
  オープン価格, shows オープン価格 in place of a price. It is shown when no
  price range is chosen and left out of every price range (the owner,
  2026-12-13, to this rule: 「ok」).
- The products are the maker's headphones and earphones that the maker does
  not mark as discontinued (生産完了). Stock is not considered. A product
  whose page later says 生産完了, or whose address leaves the maker's
  listing, leaves the page.
- The makers are read from configuration, one entry per maker. The first
  three are final, Audio-Technica and Yamaha (the owner, 2026-12-13, to this
  set: 「ok」), and further makers are added as entries.
  - All three appear at HIGH END, 秋のヘッドフォン祭 and ポタフェス in the
    database, Yamaha under two spellings.
  - A maker's entry gives its listing (a sitemap and which of its addresses
    are product pages) and its way of reading, one of the three below.
  - It also gives how a product's kind follows from what its page says, and
    any product left off by its name.
  - A maker that one of the three ways of reading covers is added with one
    configuration entry and no other change.
- Three ways of reading a product page:
  - `page`: the page's own HTML, one request per product. Name, picture,
    price and currency come from its JSON-LD Product, and the
    kind from the product type the page carries. This is final's way.
  - `html`: the page's own HTML, one request per product. Name, picture,
    price, 生産完了 and the release date (発売日) come from the elements of
    the page that the maker's entry names, and the kind from what they
    say. This is Yamaha's way: its price (希望小売価格) and 生産完了品 are in
    its HTML (the owner, 2026-12-13, to reading Yamaha so: 「ok」).
  - `browser`: the page is shown in a headless browser, which reaches no
    site but the maker's (other host names do not resolve), loads no
    picture, font or media, and keeps its cache from page to page within a
    run. Name and picture come from the page, and
    price, 生産完了 and the release date (発売日) from what it shows. This is
    Audio-Technica's way: its price and 生産完了 are filled in by the page's
    script (the owner, 2026-12-13, to trying it: 「一度試してみて」).
- The run asks the makers politely:
  - One request at a time, but for a page shown in the browser: the
    requests it makes for its own parts (style sheets, scripts, its data)
    may be open together, and no other request is open meanwhile (the
    owner, 2026-12-13, to this rule: 「ok」).
  - At least 3 seconds between one product page and the next.
  - A maker's listing is read on every run, and a product page when its
    address first appears in the listing, then again when its last reading
    is 7 days old or more. A run reads at most 150 product pages; the rest
    wait for later runs, and a product whose page has not been read yet is
    not shown.
  - A maker that refuses (HTTP 403, 429 or 503) or fails is not asked
    again in that run and is named in the run's summary. Its products
    already read stay on the page, and the other makers are read as usual.
- What the runs read accumulates in radar's state (`state/radar.db`,
  sealed in the Actions cache).
- The work runs as `python -m radar.cli field-news --out DIR`. It reads the
  listings, reads the product pages that are due and builds the page into
  DIR. It reads `config/field_news.json`, whose `makers` list holds one
  entry per maker. An option `--now`, an ISO 8601 time with its offset,
  stands in for the clock.
- It runs on jev-radar's workflow `.github/workflows/radar.yml` at its two
  daily runs of all sources (11:20 and 23:20 JST), not its hourly ones (the
  owner, 2026-12-13: 「ok」). After radar's own site is deployed, the page is
  built and deployed to the Cloudflare Worker `field-news`. A failure of any
  of this work leaves radar's collection, radar's own site deploy and the
  sealing of its state as they would be without it.
  - The deploy uses `cloudflare/wrangler-action@v4`, which installs
    Wrangler 4 and so honours `preview_urls` (from Wrangler 3.91.0).
  - The run deploys only a Worker that exists (`wrangler deployments list`
    first), so that it never creates one, which would be public until
    Access is attached. The Worker is created once by the owner on this
    machine; the token needs the Editor role on Workers (the legacy Workers
    Scripts edit), not Admin (the owner, 2026-12-12: 「(a)で」).
- The deployed page is not public: Cloudflare Access lets only the people
  the owner allows see it (the owner, 2026-12-12: 「まず非公開」).
  - The Access policy is attached to the Worker itself and covers all its
    traffic (workers.dev, any domain and every Version URL).
  - The Worker sets `preview_urls = false` explicitly.
- The lane's release-led work leaves the branch: reading the PR TIMES
  sitemap, Jev's judgement and the release page are replaced; the table
  `field_news` is replaced or removed; `config/field-news.wrangler.jsonc`
  stays.

## Verification

- Test: Given makers' sites generated reproducibly and served locally, some
  read by `page`, some by `html` and some by `browser`, the run lists on
  the page every headphone and earphone not marked 生産完了, exactly once.
  Each is under the month of its release date, or of the day it was first
  found, or under これまでの製品 as the Scope says, at its price or
  オープン価格. The page lists no other product.
- Test: Over runs on later days (`--now`):
  - A product that first appears on a later day is under that day's month.
  - A product whose page says 生産完了 when it is read again after 7 days
    leaves the page.
  - A product whose address leaves the listing leaves the page.
- Test: The run asks one request at a time, but for the requests of one
  page shown in the browser among themselves, and waits at least 3 seconds
  between product pages. It reads a product page again only after 7 days,
  and at most 150 product pages a run. The `browser` way reaches no site
  but the maker's and loads no picture, font or media.
- Test: With one configured maker answering HTTP 403, 429 or 503, the run
  builds the page with the other makers' products and that maker's products
  already read, and names the maker in its summary.
- Test: A maker added as one configuration entry, with no other file
  changed, appears on the built page with its products.
- Test: In a browser, on the built page:
  - Clicking a picture opens that product's page on its maker's site in a
    new tab.
  - Each kind and each price range shows exactly the products that match
    it, with figures that count them; オープン価格 products are shown only
    when no price range is chosen.
  - Every picture loads from its maker's server, and the built output holds
    no picture.
- Test: Wrangler 4, reading the Worker's configuration in a dry run of the
  deploy, has its Version (preview) URLs off.
- Owner: Once the owner has created the Worker and attached the Access
  policy, the page deployed from the lane's worktree is seen by the owner,
  signed in through Cloudflare Access, laid out as
  `_dev/explore/references/field-news-grid.png`: months newest first, each
  under a large year.month heading with its product count, and products in
  a grid with picture, name, maker and price. Opened without signing in,
  neither the Workers address nor the Version URL of the deployed version
  shows it.

## Preconditions

- jev-radar (GitHub yomi202703/jev-radar) is public.
  - Its workflow `.github/workflows/radar.yml` collects at :53 every hour
    and runs all sources at 11:20 and 23:20 JST (`python -m radar.cli run`).
    It translates, builds its site (`python -m radar.cli site`) and deploys
    it to the Cloudflare Pages project `jev-radar` with
    `cloudflare/wrangler-action@v3`.
  - Its state `state/radar.db` is sealed with `STATE_KEY` into the Actions
    cache after every run. Its runs share the concurrency group `radar` and
    do not overlap, and its job has a 55-minute limit.
  - Playwright Chromium is installed on its runs.
  - Its repository secrets on 2026-12-12: `CLOUDFLARE_ACCOUNT_ID`,
    `CLOUDFLARE_AI_TOKEN`, `CLOUDFLARE_API_TOKEN`, `STATE_KEY`,
    `TYPESAFE_API_KEY`.
- Cloudflare:
  - Whether `CLOUDFLARE_API_TOKEN` may deploy a Worker is not known; the
    secret is held in GitHub only.
  - Under Cloudflare's Workers authorization (2026-09-15) the legacy
    Workers Scripts edit is the Editor role, which deploys an existing
    Worker but cannot create one.
  - Since 2026-08-14 an Access policy can be attached to a Worker.
  - Creating the Worker, giving the token the Editor role if it lacks it,
    and attaching the Access policy are the owner's actions. Wrangler 4
    runs on this machine through `npx`.
- The exhibitor database is `_dev/explore/field-news/fairs/fairs.db` in the
  main checkout.
  - It holds the fairs IFA 2026, HIGH END 2026, 秋のヘッドフォン祭 2026,
    ポタフェス 2026 winter, CEATEC 2026 and FOODEX JAPAN 2027 (table
    `entry`).
  - It also holds a probe of 1,832 exhibitor sites (table `site_probe`).
  - The makers ranked from it are in `_dev/explore/field-news/majors/ranking.json`.
- Measured 2026-12-13, one request at a time, 3 s apart, with the user
  agent `Mozilla/5.0 (compatible; field-news maker reader)`. Pages are
  cached in `_dev/explore/field-news/majors/cache2/`, with notes in
  `survey.md`.
- final (`https://final-inc.com`):
  - `sitemap_products_1.xml` lists 178 product pages (`/products/<handle>`;
    an `/en/` copy also exists).
  - A product page answered 200 while Shopify kept refusing this machine's
    reads of `/products.json`.
  - The page's JSON-LD Product gives name, offers with price, `priceCurrency`
    JPY and `availability`. The page's product data carries `"type"`
    (有線イヤホン and so on), the product types the Shopify configuration
    mapped to kinds.
- Audio-Technica (`https://www.audio-technica.co.jp`):
  - robots.txt answers 404. `sitemap.xml` lists 2,231 addresses, 447 of
    them `/product/ATH-…` pages.
  - The title gives the category (イヤホン：有線イヤホン(ワイヤード),
    イヤホン：ワイヤレスイヤホン, ヘッドホン：有線ヘッドホン(ワイヤード) and
    others). The HTML gives 発売日, the JAN code and `og:image`.
  - Price and 生産完了 are filled in by the page's script from POST
    `/product/product?_method=productInfo`. Shown in a browser, they read
    価格 ￥20,570（税込） (ATH-M50x), ￥38,500（税込） (ATH-TWX9MK2) and 生産完了
    (ATH-CKB70).
  - With pictures, fonts and other sites blocked and the cache kept, the
    first page asked the maker 24 times and each later page 3 times, each
    in 1.5 to 2.6 s.
- Yamaha (`https://jp.yamaha.com`):
  - `sitemap.xml` lists 11,410 addresses. Of the folder
    `/audio/headphones/products/headphones/`, 13 are model pages.
  - Shown in a browser, YH-E700B read オープン価格 and TW-E3C 生産完了.
    HPH-MT8 showed no price.
  - A plain read of YH-E700B's page found `希望小売価格:オープン価格` in its
    HTML (`.c-text-lead b`), beside an accessory's own price. TW-E3C's
    `specs.html` holds `生産完了品` (`.p-header-products__category-label`).
    The model and the label イヤホン or ヘッドホン are in
    `h1.p-header-products__title`.
  - With the same blocking, the first page asked the maker 85 times and the
    next 2 times.
- Shown in a browser without that blocking, a product page made 170 to 410
  requests, and the browser cache is off whenever requests are routed
  through Playwright.
- Chromium started with `--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE
  <maker's host>"` reached no other site (Audio-Technica's pages asked six
  other hosts and Yamaha's three, none answered) and still showed price and
  生産完了, with the cache kept: Audio-Technica 24 requests to the maker, then
  3; Yamaha 85, then 11. Blocking per page through CDP alone let embedded
  frames (YouTube) through.
- Chromium, showing a page one at a time with its cache kept, asks a page's
  style sheets and scripts at once: on local pages modelled on
  Audio-Technica's and Yamaha's, each first page's two style sheets and
  script overlapped.
- Shopify refused this machine's program reads of `/products.json` with
  HTTP 429 from 2026-12-12 evening through 2026-12-13, while the owner's
  browser on the same network read them.
- Measurements and the record of decisions are in the main checkout's
  `_dev/explore/field-news/`, which is not in the repository (`.gitignore`
  ignores `/_dev/explore/`).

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

- Public access to the page.
- Makers beyond the first three, until each is added as an entry.
- Reaching every exhibitor: makers that sell only through a Shopify store,
  and Shopify's `/products.json`.
- PR TIMES releases and Jev's judgement of them.
- Categories other than headphones and earphones.
- A product view with more pictures or a 3D model.

## Follow-ups

## Execution notes

2026-12-13, lane 80644992-1, round 3 (makers' own sites).

- The release-led build of round 2 is gone: the PR TIMES sitemap reading, Jev
  and the release page. The table `field_news` is replaced by
  `field_news_makers` and `field_news_products`. `config/field-news.wrangler.jsonc`
  stays.
- Built: `radar/field_news.py` (`python -m radar.cli field-news --out DIR
  [--now ISO]`), the two tables in `radar/store.py`'s schema, the page
  `radar/field_news.html` (the v2 page of 3d3743a, its data now carrying the
  month, オープン価格 and the yen of other currencies), `config/field_news.json`
  with final (`page`), Audio-Technica (`browser`) and Yamaha (`html`), and the
  build step in `.github/workflows/radar.yml` limited to the all-sources
  cadence, with a 25-minute limit.
- Choices the Spec leaves open:
  - In an entry, `sitemaps` and `pages` are addresses in which `*` stands for
    one or more characters other than `/`; `kinds` are patterns over the kind
    text, tried in order; `fields` name elements by tag, class and id.
  - Audio-Technica's price is its 公式オンラインストア価格
    (`.gry_box .product_price`), as the Preconditions' ￥20,570 and ￥38,500
    are, and else its 希望小売価格; the 希望小売価格 alone read オープン価格 for
    both (failure f-ah-20261213-230439).
  - Every request, listings included, waits 3 s after the last one ended. A
    page answering anything but 200, or any error in reading a maker, ends
    that maker's reading for the run. Due pages are taken from the makers in
    turn. A run with no product to list writes nothing and exits 1.
- Measured on this machine:
  - The seven lane tests pass.
  - A live run of the lane's code from empty state, 2026-12-13 23:07 to 23:17
    JST: the listings held 177 final, 417 Audio-Technica and 13 Yamaha
    product pages; it read 150 (final 69, Audio-Technica 68, Yamaha 13) and
    left 457 for later runs; the page listed 70 products of the three makers,
    laid out as the reference picture at 1440x900.
- Not measured: whether `CLOUDFLARE_API_TOKEN` has the Editor role and passes
  `deployments list`; whether the three makers answer GitHub's runners;
  Access on both addresses.
- Owner's steps, from the lane's worktree. A placeholder goes up first, so that
  no picture is ever on a public address:
  1. `mkdir -p out/field-news && echo . > out/field-news/index.html`
  2. `npx wrangler@4 login`
  3. `npx wrangler@4 deploy --config config/field-news.wrangler.jsonc`
  4. Attach the Cloudflare Access policy to the Worker `field-news`, for all its
     traffic.
  5. `pip install -r requirements.txt` and `python3 -m playwright install
     chromium`, then `python3 -m radar.cli field-news --out out/field-news`
     (about 10 minutes for 150 pages), then step 3 again.
