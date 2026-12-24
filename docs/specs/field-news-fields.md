# field-news-fields

## Aim

The page that shows headphones and earphones shows a second field of the exhibitor database too, by the same code. The
owner, 2026-12-14: 「これ、横展開も対応できると思う？領域の」; 2026-12-24, 「ok」 to 「field-news をほかの分野にも使えるようにする。」

What holds it to one field is one cause: the field is nowhere named. It is taken for granted in the page's words and
kinds (`radar/field_news.html`), in the one list of makers (`config/field_news.json`) and in the stored state, whose key
is the maker's name alone.

## Repository

~/Projects/jev-radar

## Scope

The owner, 2026-12-24, said 「ok」 to: speakers as the second field, its makers begun with the large ones of the exhibitor
database and not a shelf of high-end models only; the headphone page kept as it is with the speaker page beside it, the two
linked; and ショッピング as the name shown, the address unchanged. Points marked (agent) were filled in by the agent.

- A field is a setting: its title, its line of text, its kinds with their labels, its fairs and its makers. A further
  field is added by its setting, with no change to the code.
- Second field: speakers. This round tries 20 makers, all in fairs.db at HIGH END 2026 or IFA Berlin 2026 (agent):
  Yamaha, Denon, Marantz, Bowers & Wilkins, Technics, Bose, Marshall, TEAC, ESOTERIC, LUXMAN, ELAC, Klipsch, EDIFIER,
  FOSTEX, JBL, Genelec, Dynaudio, Sony, Panasonic, TANNOY. Each is tried by the decision tree of docs/specs/news-brush.md
  and ends in an entry, or in the field's `left_out` with its reason, the ways tried and the date. No Shopify store is added.
- Kinds of the speaker field (agent): ポータブル (runs on a battery), サウンドバー, 置き型 (any other speaker for a room or a
  desk) and サブウーファー. Amplifiers, players, turntables, speaker units, stands and other accessories, and speakers
  built into a wall or ceiling are not shown.
- Name shown on both pages: ショッピング, with the field's own title below it. The Worker, its address and the code keep the
  name field-news, so nothing changes at Cloudflare.
- The second field is a page of its own under the same Worker, which Access covers whole, and the pages link each other.
- All fields are read in one run, within the same 20 minutes. A site that serves two fields is still one site: one
  request at a time, 3 seconds apart, 150 product pages a run. Where a site serves two fields, its pages are taken from
  the fields in turn, among the pages due again and then among those never read, so that a first read of many speakers
  does not hold back new headphones. (The owner, 2026-12-24, on the outer check: 「ok」.)
- A maker in two fields keeps its products apart by field. The headphones stay stored under the maker's bare name, and only
  speakers and later fields carry the field's name in their key. The stored headphones are not rewritten and the makers'
  entries for headphones do not change: no product loses its month or is read again because of this change, and no new
  one falls under これまでの製品 because of it. (The owner, 2026-12-24, on the outer check: 「ok」.)
- Every deploy carries the page of every field. A field that lists no product has a page that says so, and does not keep the
  other's from being deployed. When no field lists a product, nothing is written and the deployed pages stay, as now. (The
  owner, 2026-12-24, on the outer check: 「ok」.)

## Verification

- Test: From the same stored state and the same clock, the headphone page lists the same products, months, kinds and prices
  before and after the change.
- Test: Over locally served sites, a field added by its setting alone gets its page, with its own kinds and makers only.
- Test: Over locally served sites, a maker and a host in two fields: the products stay apart, and requests to the host never
  overlap, are at least 3 seconds apart and stay within the 150 pages.
- Test: Over locally served sites, a site with more due pages in each of two fields than the 150 has both fields read in
  the run, in turn.
- Test: From a stored state made before the change, a headphone product first found after it stands under the month it was
  found in, not under これまでの製品.
- Test: A field whose sites all fail leaves the other field's page as it would be.
- Test: With one field listing no product, the output holds both pages, the empty one saying so, and the links between them
  lead to a page; with none listing any, nothing is written.
- Test: Everything the three earlier Specs of this theme have tested still passes.
- Test: A live run by the lane with both fields ends its reading within 20 minutes, its time for each site kept in the
  Execution notes.

## Preconditions

- Read 2026-12-24 21:52 JST from this Mac (`_dev/explore/field-news-fields/probe/reach.py`, `reach.json`): robots.txt and one
  start page of the Japanese (or only) site of makers picked by hand.
  - Speakers, 17 makers: 15 answered 200, none a Shopify store. JBL answered 403; the site tried for ELAC, yukimu.com,
    failed on its certificate. 6 share a host with the headphone field.
  - Home appliances, 30 makers: 25 answered 200, 5 of them Shopify stores (Roborock, Anker, Tineco, SwitchBot, Kuvings).
  - Cameras, 10 makers: 9 answered 200, none a Shopify store. DJI's robots.txt forbids its sitemaps.
  - An answer of 200 does not show that products, kinds and prices can be read. A first look at product pages
    (`depth.py`, `depth.json`) is by address words only and counts no products.
- Read 2026-12-24 (`speakers.py`, `pages.py` and their json, beside the above), plain HTML, one or two product pages a maker:
  - Product addresses found on listing pages: Yamaha 29, Marshall 21, Klipsch 24 (a stand among them), Genelec 23,
    EDIFIER 22, Bose 18, Denon 16, FOSTEX 10, Sony 10, Bowers & Wilkins 5. These are counts of two listing pages at most,
    not of all speakers.
  - Not found so far: Marantz none; TEAC's page gave turntables; LUXMAN's lists all its products together; Dynaudio's gave
    range pages; Technics gave one. ESOTERIC showed no speaker listing. The addresses tried for Panasonic and TANNOY
    answered 404.
  - A yen price stands on pages read of Yamaha, Marshall, EDIFIER, FOSTEX and Technics. None was seen for Denon, Bowers & Wilkins,
    Klipsch and Genelec, whose products show 価格表示なし if the lane finds none either.
  - Two traps: Bose's pages carry 10,000円, the same on both, and Sony's carry the same three amounts on both, so neither is
    taken for the product's price; and 生産完了 or a like word stands somewhere on pages of current products (Denon Home 150).
- Of the 20 makers, 8 have a headphone entry already: Yamaha, Denon, Bowers & Wilkins, Technics, EDIFIER, FOSTEX, Panasonic
  and Sony, whose entry is named ソニー.
- Code on main, 2026-12-24 (`radar/field_news.py`, `radar/store.py`): a maker's state is keyed by its name alone, and a
  product by its address alone. `read_listings` counts a listing as a first one when the entry differs from the one stored,
  so any change to an entry marks its next new products これまでの製品. `run` writes nothing when no product is listed.
- Cloudflare, read 2026-12-24 (developers.cloudflare.com/workers/static-assets/): each Worker version has its own asset
  manifest, and a file the version does not hold is a missing asset even if another version's copy is cached.
- Sony's release of 2026-03-31 (https://www.sony.co.jp/en/news-release/202603/26-0331E/index.html): its home audio, home
  theater systems and audio components among it, is to go to a new company with TCL, provisionally BRAVIA Inc., expected to
  start in April 2027 subject to approvals. Whether the product pages change address was not found. Sony's speaker entry
  stands apart from its headphone entry, and is to be checked again around April 2027 (the owner, 2026-12-24: 「はい」).
- The headphone field's live run took 1,134 s of the 1,200 s and left 772 pages (docs/specs/field-news-makers.md). Sites are
  read side by side, but browser pages one at a time. How both fields fit on GitHub is not measured.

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

- Reading pages never read before those due again: the order stays as it is (the owner, 2026-12-24, on the second outer
  check: 「はい」).
- Food, and any third field.
- Speaker makers beyond the 20: a later round.
- Changing the Worker's name, its address or its Access policy, and renaming field-news in the code.
- Rakuten's product search API and new Shopify stores.

## Execution notes

Adopted: investigation field-news-fields, adopted on the owner's /inv adopt


Implemented 2026-12-25 (lane f70bb6e9-1).

- Settings: `config/field_news_fields.json` (the fields, in link order), the headphones' `config/field_news.json`
  unchanged, `config/field_news_speakers.json`. Pages `index.html` and `speakers.html`. The one field name in the code
  is `headphones`, whose state stays under bare names; every other field's names and addresses are stored as
  `<id>|<value>`.
- A refusal of a maker also stops the same maker in another field where the two share a site.
- Speakers: 17 makers have an entry; TEAC (every speaker listed is 生産完了), ESOTERIC (no speaker of its own) and
  LUXMAN (its one speaker is of 2007) are under `left_out`. Kinds of compact stereo systems are not shown; on-wall
  speakers are, in-wall and in-ceiling ones are not.
- Premises that did not hold:
  - Marantz's Japanese site lists no speaker: its US site is read, in USD.
  - JBL's consumer sites refuse (403): only JBL Professional (jblpro.com/ja) is read, so the speaker page holds JBL's
    studio monitors and none of its portable speakers or soundbars.
  - ELAC's Japanese distributor moved to a site listing two ELAC pages: elac.com is read, which gives no price.
  - TANNOY is readable, on esoteric.jp.
- Headphone page: old and new code over the live run's state list the same 1,344 products, field for field. The other
  "Test:" items held in throwaway checks over locally served sites (no permanent test added); the existing field-news
  tests pass (one fixture now writes the new settings file).
- Live run from an empty state on the owner's Mac (load average 80 to 90), both fields: 914 s in all, 2,561 product
  pages read, 640 left by the 150 pages a site, none left for time. The speaker field's entries for EDIFIER, ELAC, JBL
  and Sony were corrected after it, and the pages they concern read again by themselves. Refused in that run:
  ashidavox.shop (429, so all Shopify stores) and aviot.jp (429). GitHub's time is not measured.
- Seconds by site: audio-technica.co.jp 830, fostex.jp 618, sony.jp 599, edifier.com 504, mixwave.co.jp 497,
  knicom.co.jp 452, fiio.jp 444, aviot.jp 427, aiuto-jp.co.jp 417, elac.com 390, denon.com 350, shure.com 331,
  radius.co.jp 304, acoustune.jp 285, panasonic.jp 272, marshall.com 268, dynaudio.com 246, mimisola.com 245,
  musinltd.com 245, bowerswilkins.com 237, moondroplab.com 235, iriver.jp 218, kanjitsu.com 214,
  online-store.jvckenwood.com 205, beyerdynamic.co.jp 199, genelec.jp 192, ddhifi.com 183, jp.yamaha.com 170,
  roseselsa.com 133, skullcandy.jp 127, jp.technics.com 124, jblpro.com 122, pgoods.jp 121, madoo.jp 109,
  hifiman.jp 109, philips.co.jp 105, dunu.jp 105, miyaji.co.jp 89, intime-acoustic.jp 89, aiaiai.audio 85,
  klipsch.com 85, brand.ginichi.site 84, qoa.jp 84, sennheiser.com 74, 4leaf.jp 69, sivgaaudio.com 67,
  flipears.com 67, esoteric.jp 64, bose.co.jp 61, iidapiano.store 58, marketing.hibino.co.jp 56, stax.co.jp 56,
  vision-ears.de 55, wisetechdirect.jp 51, nicehck.jp 46, nuarl.com 44, bright-tone.com 33, aful.jp 31,
  rossiandwing.jp 26, Shopify stores 25, tagostudio.com 24, motheraudio.com 18, k-garage.kikutani.co.jp 17,
  melodywings.jp 16, questyle.jp 15, minet.jp 13, loob.jp 13, en.cayin.cn 13, ucotech.jp 13, cleeraudio.jp 12,
  gothamproaudio.com 11, marantz.com 10, kopek.jp 6, ndics.com 6.

Reviewed 2026-12-25 (lane f70bb6e9-1, the fixing reviewer).

- The speaker makers read live again from an empty state: 611 product pages, 17 makers, 596 s, no page left by the
  cap or for time. Both fields were not read again together. What that reading showed, corrected in
  `config/field_news_speakers.json`:
  - Klipsch: a product's address ends in `/` and the entry's pattern did not take it, so only products the menu links
    came through (10 addresses, against 73). Its site alone then took 360 s. Two Floorstanding Speakers were left out
    as stands, and two subwoofers had no kind. No other maker read as plain HTML drops addresses in this way.
  - Yamaha's SPS-3000 and SPS-5000 are speaker stands and are no longer shown.
  - FOSTEX: 6301NE, NX and ND link one shop page of the whole series, whose ¥46,200 is that of 6301NB. That page is
    not asked, and each shows the price of its own page. The rack monitors RM-3 and RM-3DT are shown.
  - ソニー's HT-S400 stood twice, under two spellings of its address. Dynaudio's MS15 and MS18 are subwoofers.
- ソニー's speaker pages say オープン価格 in their HTML for most models, as its headphone pages do; a Sony Store price
  is filled in by script and is not read. Told to the keeper for the headphones on 2026-12-25.
- The comment gate refused the lane's added comments, docstrings and help text; they are gone, and `field-news` has no
  line in `--help` (its text is `--guide`). The gate takes no change to `radar/cli.py`'s docstring, so its one line on
  `field-news` still names headphones and earphones only.
