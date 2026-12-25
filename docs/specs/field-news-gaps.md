# field-news-gaps

## Aim

The product pages show the price that a maker's page shows its reader. Told by the keeper, 2026-12-25: Sony's headphones
show オープン価格 while their pages give a price.

Sony's pages come in two layouts, and the entries read the Store's price of neither rightly (Preconditions). What stands in
the way of correcting an entry is that a run knows only that it changed, not what in it: a corrected price element makes
the next new products これまでの製品, and the pages wait up to 7 days for the corrected reading.

## Repository

~/Projects/jev-radar

## Scope

**Sony's prices**, in both fields

- Older layout: the price is that of the Sony Store block, with its 円, before any other amount.
- Newer layout: the page's HTML says オープン価格 and its script asks the Sony Store for the price. The run asks the same
  address with the product numbers the page gives, one plain request a page, under the rules for every site. No browser.
- An amount counts only where the page shows it: an answer that the Store has ended the sale or does not carry the product
  gives none, though it may hold a number. Such a product keeps what its page says otherwise, the maker's own price or
  オープン価格.

**What a change of an entry does.** This narrows the rule of docs/specs/news-brush.md that any change of an entry makes
its next whole listing a first one, and adds one case to docs/specs/field-news.md, where a page is read again only when its
last reading is 7 days old.

- Only a change in where the product addresses come from does so (`sitemap`, `sitemaps`, `pages`, `feeds`, `lists`,
  `exclude`, `colours`).
- A change in how a product page is read makes each of the maker's pages due until it has been read by the changed entry,
  over as many runs as the 150 pages a site take. Until then its product stays as it was.
- It holds against the entries stored before this work: a maker whose entry has not changed gets no page due by it.

## Verification

- Test: From saved pages of both layouts and the Store's answers, each Sony product shows the Store's price, and one
  the Store does not sell shows the maker's price or オープン価格, as its page has it.
- Test: From a stored state made before this work, with only the reading part of an entry changed: every product keeps its
  month, and a product found next stands under the month it was found in. With more pages than 150 on the site, all are read
  by the changed entry within the next runs, and no page of a maker with an unchanged entry becomes due.
- Test: With the address part of an entry changed, the products first found by the next whole listing stand under
  これまでの製品, as before.
- Test: Everything the earlier Specs of this theme have tested still passes, but for the two rules changed here.
- Live reading by the lane of every Sony page of both fields: the products with a Store price show it, the counts and the
  time kept in the Execution notes.

## Preconditions

- Sony, all 201 product pages of both entries read once from the owner's Mac, 2026-12-25 02:00 to 02:20 JST
  (`_dev/explore/field-news-gaps/probe/`, `sony_all.json`, `each.json`). Of them 38 headphones and 53 speakers are shown.
  The two agents who contradicted each other were each right on one layout.
  - Older layout, 33 headphones and 22 speakers: where the Store sells the product its price is in the HTML, 25 and 10
    of them. The headphone entry selects `.s5-sonystoreBlock__buyAtStorePrice`, which has no 円, so 1 of 38 shows an
    amount, and that one the maker's price (MDR-EX15LP 1,925 円, the Store's 1,551 円). The parent
    `.s5-sonystoreBlock__buyAtStorePriceGroupInner` reads all 25.
  - Newer layout, 5 headphones and 31 speakers: the HTML says オープン価格 for all 36. The browser drew the Store's price of
    WH-CH730N after 21 s, from `https://pur.store.sony.jp/Function/Coalition/`. The page's element
    `sony-store-purchase-lead` holds the product numbers it sends (`dataProductId`).
  - That address, asked plainly with each page's numbers, answered 200 and an amount for all 36. SRS-XV800 has status 50
    beside its 86,900: the older layout shows 50 as 販売は終了, and the browser drew no amount for it. 99 is a product the
    Store does not carry; 20, 41 and 43 go with a shown price.
  - Numbers of several products in one request bring one answer of status 99, so each page needs its own request.
  - `pur.store.sony.jp/robots.txt` answers 404: nothing is forbidden.
  - So 30 of 38 headphones and 43 of 53 speakers would show an amount, against 1 and 13 now.
- The two entries of Sony share one site and list 118 and 83 pages, more than the 150 of a run.
- Code, main at 44ce9d0, `radar/field_news.py`: `read_listings` compares the whole entry with the one stored, which is
  stored whole; `due_pages` looks at the last reading alone; `shop_page` reads a shop page by its elements only.
- All product pages were last read by run 51601656106, 2026-12-24 23:10 JST, so that without a change the corrected entry
  would read Sony's pages on 2026-12-31.
- Makers with 0 products in that run, one plain request each from the owner's Mac on 2026-12-25, about 02:00 JST:
  musinltd.com (SHANLING, iBasso, OASEAR, TWISTURA), cleeraudio.jp and nuarl.com all answered 200 in under 0.6 s. No robots.txt of
  theirs forbids the reader.
- Other sites of these brands, tried the same hour: en.shanling.com forbids ClaudeBot; twistura.com and cleeraudio.com
  answer 403; ibasso.com answers, with a Crawl-Delay of 20 s, and its menu names two earphones, AM05 and IT07. None was found for
  OASEAR and NUARL but a Rakuten shop of NUARL's.
- The same run skipped 6 pages of AVIOT and 3 of radius. Read on 2026-12-25: 5 of AVIOT's hold no product of its own page
  layout (three by title are a shop's or an announcement); its sixth was not reached, as aviot.jp answered 429 after them. Of radius's, two
  are headphone amplifiers and one, HP-TWF22, is an earphone.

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

- The makers with 0 products in the first full run on GitHub: the next round, once the full runs of 2026-12-25, 11:10 and
  23:10 JST, show whether GitHub is refused each time. (The owner, 2026-12-25, in the keeper's tab, to Sony alone now and
  the six makers in the next round: 「123全部OK.」, this being the third of three matters.)
- Sony's coupon prices, which hang on who is signed in.
- radius's HP-TWF22, whose HTML gives neither its name nor its price, and the pages of AVIOT that hold no product.
- Rakuten's product search API: a later round, as it needs an application ID from the owner.

## Execution notes

Adopted: investigation field-news-gaps, adopted by its agent, as AFK mode was at full for it

2026-12-25, lane 37e43334-1.

- Built: entry key `sony_store` (both Sony entries), the headphones' first price element now the one with
  its 円, and column `read_by` in `field_news_products`, a mark of the reading part of the entry that read
  the page. A page stored before the column takes the mark of its maker's stored entry.
- Reading part of an entry: every key but the address keys of the Scope, `name`, `news` and `shopify`.
  A change of `news` alone therefore neither makes pages due nor a listing a first one. The order of
  `kinds` is part of the reading, as they are tried in order; an entry stored before this work does not
  hold that order, so its pages are taken as read in the order the entry has at the first run.
- Sony's script also hides the amount where the answer has `ph` 1 and `yotei` 0; the run does the same.
  No page answered so.
- Live, the lane's code from an empty database on the owner's Mac, 2026-12-25, 11:28 to 11:41 JST: all 118 headphone and 83 speaker pages read, none skipped, over two runs of 150 and 51
  pages (583 s and 197 s), with 36 Store requests. Shown with an amount: 30 of 38 headphones and 43 of 53
  speakers. Without one: 8 headphones and 10 speakers, among them SRS-XV800 (status 50). Store statuses:
  20 on 34 pages, 41 on 1, 50 on 1.
- Old code, then the lane's, over those saved answers: 1 and 13 amounts before, 30 and 43 after the two
  runs, every product keeping これまでの製品; two rows removed beforehand came back under 2026.12; an
  unchanged maker's page was not asked. With an address key changed too, the two came back under
  これまでの製品.
- From a GitHub runner (run 51712341426), one Sony page and one Store request both answered 200.
- The review found that reordering `kinds` alone made no page due; it does now, with a permanent test.
  The 40 tests of `tests/test_field_news.py` pass.

