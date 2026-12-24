# field-news-makers

## Aim

The field-news page shows the brands of 秋のヘッドフォン祭 and ポタフェス, not only 28 makers, and still reads each
product page again in its time. The owner, 2026-12-15, on seeing 28 makers: 「そもそも少ないよなって感じるんですが。企業数の割に」.
On 2026-12-24 the owner said 「ok」 to: 「field-news のメーカーを増やす。サイトのある180ブランドを、載せるか、載せられない理由を残します。」

The page stays. On 2026-12-24 the owner first said in the tab of run-schedule that field-news could be removed, then here:
「あ、newsはみないがshoppingはみるって感じだ」, and 「はい」 to the question whether the page looked at is this product page, to be kept
and given more makers.

What holds the number of makers down is one cause: a run asks all sites in a single queue, so each maker added
lengthens every run, even one with no product page due.

## Repository

~/Projects/jev-radar

## Scope

**Brands**

- Each of the 180 brands that fairs.db gives a website ends in one of two places: an entry under `makers` in
  `config/field_news.json`, or an entry under a new list `left_out` there, with the brand, the reason, every way tried
  with what it met, and the date. 144 of the 180 are untried; 28 have an entry; 8 were tried by news-brush, and their
  reasons move from the guide into `left_out`.
- The list of the 180 brands, each with the fairs it is at and its own link where it has one, is kept in the repository,
  made from `_dev/explore/field-news-makers/brands.json`, which git ignores.
- A brand is tried by the decision tree of docs/specs/news-brush.md. The 16 brands whose link in fairs.db belongs to
  another brand (Preconditions) have their site looked for first.
- Brands of one distributor share its page template: each brand still has its own entry, whose listing is the
  distributor's page of that brand.
- No Shopify store is added in this round, e☆イヤホン among them. A brand whose link leads to one is read from another
  page of its maker or its distributor where there is one, found by the same tree, and is else left out, the reason
  being Shopify's limits and terms and not a fault of the brand. (The owner, 2026-12-24, on the outer check: 「ok.」 This
  takes back the use of e☆イヤホン's brand pages agreed earlier that day.)
- final, ASHIDAVOX and Fosi Audio, which are Shopify stores and on the page already, are read as before (the owner,
  2026-12-24: 「ok.」).
- A site whose robots.txt forbids the reader or Claude is not read; another site of the brand is looked for, and with
  none the brand is left out for that reason.
- A service that makes no product of its own is left out as not a maker.

**Reading side by side** (the owner, 2026-12-24, to reading different sites at the same time, one request at a time
to each, with the 150 pages counted for each site: 「はい、どちらもそれでOKです」. It changes "one request at a time" and
"at most 150 product pages a run" of docs/specs/field-news.md.)

- Sites are read side by side. To one site there is still one request at a time, at least 3 seconds apart, and at most
  150 product pages a run. Brands on the same host are one site. All Shopify stores together are one site, whatever
  their hosts.
- At most one browser page is open at a time.
- A refusal (HTTP 403, 429, 503) is not asked again in the run, as docs/specs/news-brush.md has it. A 429 from one
  Shopify store stops all Shopify stores for the run; the summary names each of them, and their products already read
  stay on the page. (The owner, 2026-12-24, on the outer check: 「ok.」)
- One site's failure or slowness holds up no other site. The 20 minutes for all reading stay as the upper bound.
- Each page is still read again when its last reading is 7 days old.
- The run's summary gives, for each site, the time it took and the due pages it left.

## Verification

- Test: Every brand of the 180 is in `makers` or in `left_out`, in exactly one of them, and each `left_out` entry has a
  reason, the ways tried and a date.
- Test: Over locally served sites, requests to one site never overlap and are at least 3 seconds apart, two hosts
  marked as Shopify stores count as one site, and requests to different sites do overlap.
- Test: A site that answers slowly or refuses leaves the other sites' products read in the same run.
- Test: After a 429 from one Shopify store, no Shopify store is asked again in the run, the summary names them all,
  their stored products stay on the page, and the other sites are read.
- Test: No entry under `makers` but final, ASHIDAVOX and Fosi Audio is marked as a Shopify store.
- Test: For generated sets of sites and page counts within the capacity, runs twice a day read every page again within
  7 days and 12 hours of its last reading.
- Test: Everything docs/specs/field-news.md and docs/specs/news-brush.md have tested, except the two rules
  changed here (one queue for all sites, 150 pages for the whole run), still passes.
- Test: A live run by the lane with all entries ends its reading within 20 minutes, its summary kept in the
  Execution notes with each site's time.

## Preconditions

- Brands, read 2026-12-24 (`_dev/explore/field-news-makers/brands.py`, `brands.json`): the two fairs name 243 distinct
  brands after NFKC. fairs.db gives 180 a website, but 164 have one of their own: `potafes()` in the fair collector
  reads past a brand's box, so 16 carry the next brand's link. A copy of fairs.db is beside brands.py.
- 130 of the 144 untried brands have a site of their own, on 64 hosts (`probe/survey.json`). The start pages of 122
  answered 200. Not read: AIAIAI and JBL (403), three brands on 01diverse.jp (429), Qobuz (robots.txt forbids every
  reader it does not name), and MOONDROP and パイオニア, whose robots.txt forbids ClaudeBot. That count of 122 includes
  ピヤホン, whose page shows its text only by script.
- The start pages link about 1,300 product-like addresses, counted to 60 a brand, accessories and amplifiers among
  them. How many are headphones or earphones is not measured.
- Time of a run, from the logs of 21 full runs, 12-15 to 12-24: six runs with 0 to 6 product pages to read took 13.5 to
  13.9 minutes. Runs with much to read end at 19.4 minutes with 123 to 146 pages read.
- The listings of 27 makers (Audeze left out), read from this machine 2026-12-24 (`probe/listing_cost.py`): 99
  requests, 758 s when added up, 362 s side by side. SHURE alone took 43 requests and 349 s, as its sitemap has 42
  parts. Its two listing pages link 14 models, while the page shows 16.
- Shopify: asked side by side on 2026-12-24, stores on 8 hosts answered 429, 14 answers in all, and no host that is
  not a Shopify store did. Asked again soon after, one at a time, 6 of 10 requests were answered; ditaaudio-japan.com (twice), store.grapht.tokyo and
  www.itohya.jp answered 429 with Retry-After 60. In the 21 CI runs no 429 is logged for final, ASHIDAVOX or Fosi
  Audio, all Shopify stores. How the others answer GitHub's runners is not known.
- Shopify's rules, read 2026-12-24:
  - Its changelog of 2026-05-07 (shopify.dev, "Bots and agents should identify themselves via Web Bot Auth") puts bots
    that do not sign their requests under the strictest limits on hosted store pages.
  - Since October 2026 operators report on its forum 429 with Retry-After 60 from the first request, and again after
    waiting (community.shopify.dev, topics 39007, 39978, 39631, 39291). One was answered once its registration was approved.
  - Its API terms (last updated 2026-10-07) bar scraping any Merchant Store without written authorization. They are
    written for users of its API and do not say whether they cover a reader of public pages. Staff wrote in topic
    39291 that the unauthenticated product data falls under them and that registering a bot authorizes no indexing.
  - e☆イヤホン's `agents.md` asks server-to-server requests to use Web Bot Auth.
- Of the 144 untried brands, 34 link to a site the survey took for Shopify, 12 of them to e☆イヤホン. One of the 34,
  Moeetech, answers from an address outside Shopify's, so whether it is such a store is to be seen when it is tried.
- The owner, 2026-12-13, on makers with only a Shopify store: 「そこまで追う必要はないと感じました。」 (docs/specs/field-news.md)
- Investigation run-schedule means both full runs to end within 30 minutes of 11:20 and 23:20 JST, and asks that
  field-news take no longer than now (the board, 2026-12-24).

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
  reads it, is taken to hold everything the latest `scripts/setup_repo.py` on
  agent-harness's main sets up in it, without this work's own change to it.
  The repository of the lane's own worktree is included. A repository the work
  itself creates is not, nor is another side's repository, which the work
  hands a change in to or keeps a private copy of. What a repository has since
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

- The field as a setting, and the food field: later rounds of this theme.
- The hours of the runs: investigation run-schedule.
- The 63 brands of 秋のヘッドフォン祭 that fairs.db gives no website.
- A list on the page of brands left out: the reasons stay in the repository.
- New Shopify stores, the reading of their product data (`products.json`), and registering the reader with Shopify.
- Shop search APIs as a source for brands whose own pages cannot be read (the owner, 2026-12-24, to going on without
  them: 「ok.」). Yahoo!ショッピング's is not open to this work. Rakuten's is for a later round: its official pages answered
  503 on 2026-12-24, so its terms on storing what it returns are not known. Shopify's own catalog allows product data to
  be kept 24 hours and prices 10 minutes, and no standing product database without consent.
- Another name for field-news.

## Execution notes

Adopted: investigation field-news-makers, adopted on the owner's /inv adopt

### Lane b50baeef-1, 2026-12-24

**Result.** The 180 brands: 105 entries (28 there before, 77 new) and 75 in `left_out` (28 for Shopify, 27 with no
headphones or earphones). The list is `config/field_news_brands.json`; `FIIO` and `YAMAHA` there point at the entries
`FiiO` and `Yamaha` through `entry`. `field-news --guide` prints the tree and every left-out brand.

**Choices the Spec did not fix.** A site is a host, `www.` aside. A refusal still stops one maker, except a Shopify 429.
A page due for re-reading comes before a page never read. Changed entries from before: final, ASHIDAVOX and Fosi Audio
marked `shopify`; AVIOT leaves out `/product/ac-`. One existing test now asks that the 25 makers be configured, not
that they be the only ones.

**Found and fixed on the way.** A browser call with no time limit never returned in the first live run, which stood
still past 20 minutes (which call was not identified; `page.content()` on a script that never yields reproduces it).
A browser now has 60 s for a page and is ended past it. Also: EUC-JP pages with ① or Ⅱ, 発売日 written in digits, a
query that names a product being dropped from its address, an address with kana that could not be requested.

**Live run**, all entries, empty state, this Mac at a load average near 300, 19:26 JST: reading ended in 1,134 s;
1,955 product pages read, 772 due pages left for later runs, 1,261 products of 100 makers on the page. Seconds per
site: Shopify stores 24 (284 left); audio-technica.co.jp 857 (267 left); jp.yamaha.com 65; nicehck.jp 50; questyle.jp 18; ddhifi.com 155; fostex.jp 312; kanjitsu.com 233; minet.jp 16; iriver.jp 219; madoo.jp 120; sony.jp 502; aviot.jp 9 (122 left); radius.co.jp 317 (3 left); fiio.jp 463; skullcandy.jp 138; denon.com 261; bowerswilkins.com 37; philips.co.jp 106; shure.com 390; edifier.com 264; beyerdynamic.co.jp 211; acoustune.jp 303; panasonic.jp 197; wisetechdirect.jp 53; brand.ginichi.site, ginichi.site 106; mixwave.co.jp 518; knicom.co.jp 533 (101 left); mimisola.com 257 (1 left); aiuto-jp.co.jp 433; musinltd.com 261; iidapiano.store 64; 4leaf.jp 74; loob.jp 17; en.cayin.cn 14; kopek.jp 9; miyaji.co.jp 92; k-garage.kikutani.co.jp 23; ndics.com 7; aful.jp 31; dunu.jp 109; marketing.hibino.co.jp 64; cleeraudio.jp 15; hifiman.jp 120; melodywings.jp 18; nuarl.com 51; qoa.jp 88; stax.co.jp 64; jp.technics.com 28; online-store.jvckenwood.com 239 (1 left); ucotech.jp 15; motheraudio.com 23; rossiandwing.jp 30; gothamproaudio.com 14; pgoods.jp 178; intime-acoustic.jp 97; tagostudio.com 28; aiaiai.audio 100; moondroplab.com 251; sennheiser.com 44; sivgaaudio.com 74; bright-tone.com 37; flipears.com 65; vision-ears.de 56; roseselsa.com 180; shop.miyaji.co.jp 88.
After it, five entries (SENNHEISER, ROSESELSA, Victor, AVIOT; Canpur moved to `left_out`) and the kana address were
fixed and each checked on its own; there was no second full run.

**Open after the run.** final-inc.com answered 429 at its first product page, so none of the three Shopify stores'
284 due pages was read; in the first, hung run they were nearly all unread too. The last two full runs in CI show
final with 80 products and no refusal. Whether the closer spacing to one site or this Mac's requests that day caused
it is not determined; the run summary of the first production run will show it.

**Rule broken while looking for Canpur.** Three pages of lanstar.asia were requested although its robots.txt forbids
Claude; it was found on reading the rest of that file, nothing of it is used, and no other of the 1,154 research
requests was to a forbidden address. None of the 3,115 addresses the entries gave or listed is forbidden.

**Premises that did not hold.** A link to a Shopify store or to another brand did not mean there was no other site:
OASEAR, LOOB AUDIO, Hongshu, Saint XIII, ROSESELSA, FlipEars and VISION EARS are read from one. Moeetech makes no
headphones. TAGO STUDIO's product pages are not Shopify's (its cart is). SGENE is itohya's own label. The CI step
`field-news` already takes 19.4 minutes with 28 makers, so the 20-minute limit does not lengthen it.

### Review of lane b50baeef-1, 2026-12-24

**Checked.** One robots.txt request to each of the 68 hosts the entries name: none forbids an address given, and only
the three known hosts are Shopify stores. Over local servers: 3 s between requests to one site, two Shopify hosts as
one site, different sites overlapping, a 429, a 403 and a slow site leaving the others read. Over generated sites and
page counts, every page was read again after 7 days. The product pages of the 77 new entries were read live, without
SHURE and the other entries from before, all but 91 of GRADO's; there was no second full run.

**Fixed in the entries.** What that reading showed under a wrong kind or as a product: GRADO read its phono cartridges,
styluses and ear pieces as headphones (its list is now the headphone panel and the earphones, without the models the
listing heads as discontinued); intime a T-shirt, a pouch, filters and drivers; AIAIAI pages not found, a speaker pair,
a contact page and one edition twice; HiBy W4 and LETSHUOER DT03 (converters), TWISTURA String and qdc Dragon Ribbon
(cables). Victor's inner-ear and wireless headsets, MOONDROP's OWS models and ピヤホン's TE- and ピッドホン models had
another kind. VISION EARS, ZMF headphones, GothamProAudio, sloflo and Technics EAH-TZ700 now have a picture from the
page. TAGO STUDIO, SIVGA and ROSESELSA still show none: their pages show only other products', none, or addresses that
expire within about a day.

**Fixed in the guide.** Canpur was still named as read at a distributor, and Linsoul's reason stood in the guide as of
a brand not at the fairs; it is one of the 180, and its reason is in `left_out` alone.
