# field-news-empty

## Aim

No maker stands on the product page with nothing and without a reason. Six headphone makers had 0 products in both full
runs on GitHub with the new makers: SHANLING, iBasso, OASEAR, TWISTURA, Cleer and NUARL.

The cause they share: their three sites refuse GitHub's runners, while their entries were tried from the owner's Mac alone
(Preconditions). And a run says the same of a maker that failed once as of one that never had a product.

## Repository

~/Projects/jev-radar

## Scope

**The six makers**, in `config/field_news.json`

- Cleer is read from its official Chinese site, cleeraudio.cn, in the browser, with its prices in CNY: the earphones and
  headphones of the site's product menu, without its speakers, charging cases and payment page.
- iBasso is read from its own site, ibasso.com, with its prices in USD: its two earphones, as stock is not considered
  (docs/specs/field-news.md). An entry can give its site a longer pause between requests than the 3 s, and iBasso's gives
  the 20 s its robots.txt asks for.
- SHANLING, OASEAR, TWISTURA and NUARL move from `makers` to `left_out`, each with the reason, every way tried
  with what it met, and the date, as Preconditions has them.

**Trying a maker.** The guide in `radar/field_news.py` says that a site counts as readable only once it has answered the
reader's own request in several separate jobs on GitHub's runners, each job's outbound address noted, as that is where the
runs ask it and the runners' addresses differ.

**A maker that stays empty**

- A run keeps, for each maker with nothing on the page, since when that is so. Having a product again ends it.
- Once a maker has stood empty for 3 days, each full run names it, with since when and what the run met at its site, in
  one error annotation for all such makers, which the run's page on GitHub shows without its logs. The product page itself
  names none, as docs/specs/news-brush.md has it.
- It changes nothing else: the pages are written and deployed as before, and the step does not fail by it.

## Verification

- Test: Each of the 180 brands is still in exactly one of `makers` and `left_out`, and each of the four has its reason,
  ways tried and date.
- Test: From saved pages of cleeraudio.cn, the listing gives the products of the menu; each earphone and headphone shows
  its name, kind, picture and CNY price, and no speaker, charging case or payment page is shown.
- Test: From saved pages of ibasso.com, its two earphones show with name, picture and USD price, and no other product of
  the site does. Requests to it are at least 20 s apart, and those to a site without a pause of its own 3 s, as before.
- Test: Over runs at set times, a maker empty for less than 3 days is not named; from 3 days on it is, in
  the annotation; one that gets a product is named no more, and its count starts anew if it empties again.
- Test: A database made before this work is taken on, and a maker taken out of the settings is not named.
- Test: Everything the earlier Specs of this theme have tested still passes, but that these six are read as before.
- Live reading by the lane of every page of Cleer's menu, its products and time kept in the Execution notes.

## Preconditions

- Asked with the reader's own request from a GitHub runner, 2026-12-25, run 51725775999
  (`_dev/explore/field-news-empty/probe/`), and from the owner's Mac in the same hour, when all three sites answered 200:
  - nuarl.com: the TCP connection was not opened in 15 s, so the runner is refused before it has said what it is.
  - cleeraudio.jp: 403 from its host, Xserver, to robots.txt as to the listing.
  - musinltd.com: the connection opened, then closed without an answer, to robots.txt as to the listing.
  - The client was the same Python program both times. For the last two, whether they go by the runner's address or by its
    Linux network software was not told apart; either is a refusal, which is not got round.
- The full runs 51601656106 and 51707160028 met the same at each of the three. No other maker had 0 products in them.
- So did four separate jobs of run 51727684512, 2026-12-25, in which ibasso.com and cleeraudio.cn answered 200 each time.
  That makes 7 of 7 jobs refused by the three sites. The four jobs' addresses were Microsoft's, in three regions.
- GitHub may run standard Linux jobs on AWS too since 2026-10-28, from further addresses, and a job cannot choose
  (https://blog.github.com/changelog/2026-10-28-github-actions-adds-multi-cloud-compute-to-improve-reliability/). No job
  here is known to have run there, so what the five sites answer there is not known.
- Other official sites of the brands, from the owner's Mac, 2026-12-25:
  - SHANLING: en.shanling.com forbids ClaudeBot; shanling.com is a Shopify store.
  - TWISTURA: twistura.com is a Shopify store. New Shopify stores are not followed (docs/specs/field-news-makers.md).
  - iBasso: ibasso.com lists two earphones, IT07 and AM05, both out of stock, and none of its headphones. It asks for 20 s
    between requests. A draft entry (`probe/ibasso.py`) reads both from the saved pages.
  - OASEAR and NUARL: none found by web search.
  - Cleer: cleeraudio.com answers 403. cleeraudio.cn answers, and its robots.txt forbids only the account and cart pages.
  - A GitHub runner got 200 from ibasso.com and cleeraudio.cn, for robots.txt and a product page of each (run 51726060758).
  - Read by this repository's reader with a draft entry (`probe/cleer_cn.py`) on a GitHub runner, run 51726631955: the menu
    and its 28 pages in 163 s, each with name, picture and CNY price. They are 21 earphones and headphones, 4 speakers, 2
    charging cases and a payment page. The draft entry does not yet leave the last seven out.
- GitHub shows at most 10 warnings and 10 errors of a step on a run's page; the run gives one warning a maker that failed.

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

- Getting round a refusal: another address, client or proxy for the three sites.
- A notice outside the run's page, such as an issue on GitHub.
- Rakuten's product search API for the brands left out: a later round, as it needs an application ID from the owner.
- A maker whose products stay on the page while its site no longer answers.

## Execution notes

Adopted: investigation field-news-empty, adopted by its agent, as AFK mode was at full for it

Implemented (lane 2fc1e7dc-1, 2026-12-25). No premise of this Spec was found wrong.

- Cleer: a product page of cleeraudio.cn names no category, only a tagline, so the menu's group headings decide:
  a new list option `holding` takes the groups headed 耳机 (21 pages); the other 7 are not asked. The kind goes by
  the name: ALPHA, NEXT, ENDURO and Clip (the menu's 头戴式 group) are headphones, any other wireless, so a new
  over-ear model under a new name would show as wireless.
- iBasso: the addresses `am0*` and `it0*` of its product list. The entry key `pause` (20) is also waited before a
  redirect is followed, and such a site has no browser fallback, as the browser asks a page's parts together.
- Kept in the new table `field_news_empty`. A field's maker is counted apart from another field's of the same name.
- Live reading of all 28 pages of the menu, from the owner's Mac: 161 s (listing 27.5 s), each page with name,
  picture and CNY price.
  - Earphones and headphones, 21: Cleer Bridge 鹊桥 Pro版 1599; ARC 2 运动版, 音乐版, 游戏版 699 each; ARC 3 明星版 899,
    运动版Pro 1214, 定制版 1399; ARC 5 音乐版 1399, 游戏版 1599, 游戏Plus版 1799; ALLY PLUSⅡ 1099; Cleer SENSE 1299;
    ROAM SPORT 1099; ALPHA 1499; NEXT 6999; ENDURO ANC 1199; Clip 时尚版 1099, 时尚版Pro 1399, 尊享版 1799,
    清宫戏画联名 1599, 加措联名 1599.
  - Left out, 7: CRESCENT 8999, HALO 809, STAGE 1099, MIRAGE 11999 (speakers); ARC 3 充电仓 325, ARC 5 充电仓 399;
    补单链接 500 (the payment page).
- With the two entries and this code on a GitHub runner (run 51731625114, address 20.118.246.75): Cleer 21 products
  and iBasso 2 in 123 s, none skipped; iBasso's three requests were 20.4 s and 20.3 s apart.
