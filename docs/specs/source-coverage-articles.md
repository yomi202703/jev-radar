# source-coverage-articles

## Aim

A post of an official source stands on the site under the day it was published, and nothing but posts stands there.

The cause the faults share: the article reader takes a date it finds on an opened page without asking whose date it is,
and what it once stored is never asked again. So an update note, a date in the prose or a neighbouring post dates a
post; a listing page passes for a post by the date of a post it lists; and a wrong date, or a day wrongly marked as
read, outlives every repair of the reader. docs/specs/source-coverage.md settled this for the dates on an index; this
work does it for the opened page and for what is stored.

## Repository

~/Projects/jev-radar

## Scope

The date of a post (`radar/sources/org_blogs.py`):

- Where the index card states a date and the article's date is more than a day away from it, the card's is taken. One
  exception: the article's publication metadata is taken when the first full date in its visible text agrees with it.
  Within a day of each other, metadata stays, as it carries the time.
- Without a card date the order stays as it is.

What is a post, where the roster names no place of the posts:

- On an index that states dates for its posts, a link without one is a post only in a place where dated ones sit.
- In such a place, a page without publication metadata is no dated post when every date on it stands inside the card of
  another link. Where a date stands counts, not which day it is: a post may share its day with a related one. This holds
  for sources with a named place too.
- These rules judge a link for the source whose index holds it: a post that another source gives stays.
- Writer engineering, whose index dates none of its posts, and EleutherAI are read from the feeds of their own sites.
- Pages these rules do not reach are kept out by the roster entry of the source, by the paths of the listings: on an
  index that dates few of its posts, and the listings with a date of their own at Anthropic, Uber and Suno.

What is already stored:

- What the reader stores carries the version of its rules, which a later repair raises. A date stored under an earlier
  version is asked again once, for every official item of the 30 days the site shows and for
  every link met on an index. A corrected date is written to `link_dates` and to `items`; `upsert_items` leaves the
  date of a stored item as it is today. An item found to be no post loses its place on the site; its row stays.
- Each source is read back over 30 days once under the new version, as the days on which posts were missed are marked as
  read. A quarter of the sources is done in each of four full runs, so that no run grows by the whole of it.

The command `radar.cli coverage` is taken away with its arguments. It counted what reached the reader through the
sending to ChatGPT, which the goal has given up, and the page 収集状況 shows the state of the sources.

## Verification

- Test: on the saved pages, each post whose card and article differ gets the date this Spec's rule names, among them
  those of FAR.AI, OpenAI, KT, Upstage, Alibaba Cloud and Suno; no post whose two dates agree changes its day.
- Test: on the saved pages, no listing, author, topic, tag, legal or home page is given as a post, and every real post
  the reader gives today is still given, by that source or another, save one that states no day of its publication.
- Test: over a database holding wrong dates and listing pages as an earlier reader stored them, one round of full runs
  corrects both tables, takes the listing pages off the built site, keeps their rows, and asks no page again after that.
- Test: a post lost to a wrong date, and one dated on a day already marked as read, are on the built site after the
  look back; a quarter of the sources is looked back over in one full run.
- Test: `radar.cli coverage` is not a command, and nothing in the tree names it.

## Preconditions

Measured on 2026-12-25 from the owner's Mac: the indexes of 151 sources, about 3,600 pages behind them and the
published site. The evidence is in `_dev/explore/source-coverage-articles/evidence/`.

- Card and article agree within a day for 1,607 posts and differ for 133. Where the article's date was guessed from its
  text (75), the card was right in every case opened. Where it came from metadata or page data, the card was right for
  FAR.AI and OpenAI (date of the last edit) and KT (a day before the post was out); Suno's card was wrong, as its
  excerpt names another day. The date rule was tried on all 48 differing posts with metadata: it takes Suno's metadata
  and the card for the other 47, 44 of which state the card's day in their own text.
- Of 520 items on the site that a card can be held against, 30 are more than a day off.
- At least 47 items on the site are listing, author, topic, tag or legal pages, from 16 sites; Suno, Anthropic and ETH
  Zurich are not the only ones.
- The rule of the place was tried on the 333 undated links whose page states a recent date: it leaves out 156, 28 of
  them on the site now. The posts among those 28 are given by another source (Thinking Machines, Apollo Research,
  Replit), save 6 papers of IBM Research, whose pages state the day of the conference and none of publication.
- The feeds of Writer engineering and EleutherAI answer and give posts only, each with its day of publication.
- The rule of the cards was tried on all 122 undated links in a place of posts. It leaves out 34, 2 of them on the site,
  both category or tag pages of Preferred Networks; five are posts that state no date of their own (Qoder, OpenAI).
  13 listings pass it, none on the site. Comparing days alone would have left out real posts of Stanford HAI and OpenAI.
- 110 posts of the last 30 days that an index dates were not on the site by themselves: 10 are merged into a story, 13
  come from sources filtered for AI, and 87 are missing. A wrong date explains a few; most are read by today's reader
  but lie on days marked as read (Epoch AI, Asana, LMArena, Preferred Networks).
- The lane of source-discovery (ceee1f31-1) changes `radar/sources/org_blogs.py`, `config/org_feeds.json` and
  `radar/cli.py` too: it reads the roster through `followed.roster()`, takes the meta field `publish_date` as publication
  metadata and adds 13 sources. This lane starts after it has landed and holds its rules for those sources too.
- The stored database is sealed and was not read: what it holds is known only through the site and the logs.
- The full run of 12-24 23:10 JST read all sources in under 5 minutes. Jev judged up to 148 items for about $0.005, so
  the look back costs a few cents at most.

## Constraints

- The worker completes the work in the lane's worktree within the lane
  contract. The owner decides irreversible operations, and the farm merges the
  finished lane's PR.
- What can be measured now is measured now, not left for later. When a
  measurement needs the owner's action, everything that action makes
  measurable is measured once the owner has taken it.
- The Spec writes no illustrative example: no made-up value, path, name or
  text that stands for a kind of thing.
- No verification screen is solved, no client is disguised, certificates are verified, and the database leaves the
  machine only encrypted.
- No collection run is started by hand and nothing is deployed by hand: the scheduled runs do the repair.
- The roster changes only in the entries this Spec needs.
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

- Publishing posts that state no date.
- The article limit per run, and new sources.
- Posts older than the 30 days the site shows.

## Execution notes

Adopted: investigation source-coverage-articles, adopted by its agent, as AFK mode was at full for it

Lane c1570d11-1, 2026-12-25:

- Over the investigation's saved pages of 151 indexes, the earlier reader with its roster against this one, each on an
  empty database: 659 items are given by both, 14 of them under another day, each the card's, which is more than a day
  from the article's; 9 are new; 205 are given no more. Of the 133 saved posts whose card and article differ, all take
  the card but Suno's one.
- A database the earlier reader filled, joined with the official items of the published site, then full runs: a quarter
  of the sources is read back in each of four, both tables are corrected, the listing pages leave the site and keep
  their rows, and the later runs ask a stored page again only where it did not answer.
- "The first full date in its visible text" has to know `2026.12.14`: without it two KT posts took the metadata of an
  earlier draft.
- A node that holds the page's `h1` or `main` is never the card of a link. Without this the "card" of a footer link was
  the whole page, and two posts read as having no date of their own.
- A stored item that has left its index is judged by its page and the roster alone: whether a card dated it is not
  known any more, so the place of posts says nothing about it, and it is taken off where every date on the page is
  another post's. Where no page of it was ever stored, its day, the card's, stays.
- A stored page that does not answer is asked at the next reading again and counts as no gap.
- The rules alone leave listing pages on the site: a card dates them, or they have a date of their own, or their index
  dates nothing (Stanford HAI News). The roster's `not_posts` keeps those out, past the Anthropic, Uber and Suno ones
  the Spec names: 28 entries changed in all, the two feeds among them.
- Premise found wrong: the roster's place of the posts can name another place. Nscale's named `/services/`, its
  product pages; it is `/blog/` now. Spotify's named `/category/` and gave category pages under the day of their newest
  post; without it the reader gives the 13 posts of the index. Particle's named `/legal/` and gave its legal pages; it
  reads `/blog/all` now.
- MIT CSAIL Alliances dates only the posts at its root on the index, so the rule of place would drop two spotlight
  posts that state their own date; its entry names both places.
- Dropbox product updates and Sidekick Robotics state a month and no day. Where the roster names the place of the
  posts, such a page is dated by its month as before; elsewhere the month may be any the prose speaks of.
- Two sources can share a post, so the day a card gave is stored as settled: a source whose index has no card for it
  does not move it, and a card read later sets both tables right. Whether an item is no post is said at every reading,
  as another source may have held the page at the last one.
- Over the saved pages again after the review, 16 parts of the roster by host, six full runs each: no known listing on
  the site, no known post taken off, no day against the rule, no day that moves after the fourth run.
- No longer given, beyond the listing, product, legal and home pages: Qoder's serverless-harness post and OpenAI's
  GPT-6 Astra (no publication day), the IBM Research papers, as the Spec says, Anthropic's disclosure dashboard, an
  AI21 event page and Arena's leaderboard changelog. The two posts of replit.com/blog that the changelog source gave
  stand in the Replit Blog feed.
- The Writer engineering and EleutherAI feeds answered GitHub's runner 200, with 10 and 56 entries (run 51738319499).
- The site shows an official item for 30 days from the day it was read, not from the day it states: on 2026-12-25, 183
  official items on it stated a day more than 30 days back, two of them listings the roster names. So the stored items
  asked again are those read in the last 30 days.
- A stored item can stand under an address that differs from its index link by the closing slash (one of OpenAI's does).
  It is asked by itself and takes the day of the card of that link.
