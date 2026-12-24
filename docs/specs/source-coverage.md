# source-coverage

## Aim

Every official source on the roster is one that can be read, and the report of gaps names lost articles only. The
owner, 2026-12-24, said 「ok」 to 「毎回読めないソースを、読めるようにするか外す。」

The cause the faults share: what a source is (its address, its layout, where its posts live) is written once, when it is
added, and nothing holds it against what the site answers later. A blog that moved, closed or began to refuse is asked
again in every run without end. A source with no known place for its posts treats every link of its site as a possible
article, so a login page that does not open is counted as a lost one.

## Repository

~/Projects/jev-radar

## Scope

Which sources go is settled: the owner, 2026-12-24, said 「ok」 to taking Magic, Harvard Kempner and Cadence off the
roster, and Perplexity Blog only if it cannot be read from GitHub either. The owner had been told what each would lose,
Cadence's only official source among it. After the outer check the owner, the same day, said 「ok」 to taking Micron Blog
off as well if GitHub is refused there, and to the changes the check led to: Upstage, Berkeley Sky, Stripe, the trial of
Perplexity over several runs and the 3 days below. After the second outer check the owner said 「ok」 to clearing the
partial chain flag and to the count of undated posts. The rest of this section was shown to the owner, who did not object.

A source taken off stays in `config/org_feeds.json` with `enabled` 0 and its `disabled_reason`, as earlier ones do.

Sources that failed in all 13 full runs of 12-18 to 12-24:

| source | cause found on 12-24 | what is done |
| --- | --- | --- |
| Mistral Docs Changelog | moved to `/resources/release-notes`, new layout | read with the existing `blocks` reader; tried on the live page, 8 entries, the newest of 12-21 |
| Micron Blog | the plain browser is rejected and the page as served holds no posts; the sitemap lists them | read the changed posts from the sitemap of `my.micron.com`, the host the newsroom is already read from on GitHub, dated by each post's own `datePublished`; tried on `www.micron.com`, the newest of 11-30. Taken off if GitHub is refused; the newsroom stays |
| Berkeley Sky | the server leaves out an intermediate certificate | carry the public intermediates of both issuers it has used in 2026 (InCommon RSA OV SSL CA 3, Sectigo Public Server Authentication CA OV R36), for this host only, with `VERIFY_X509_PARTIAL_CHAIN` cleared, so that the chain is still verified up to a root on Python 3.13 and later too; tried with the second, answers 200. 4 posts in 2026, the newest of 05-11 |
| Perplexity Blog | 403 to the plain fetcher | read with `render`, the plain browser; it works from the owner's Mac, not yet known from GitHub. Tried there in several runs at different hours, as another project met recurring challenges; taken off if all are refused |
| Magic | `/blog` is gone; the company says it stopped its model work and became Longrun | take off |
| Harvard Kempner Deeper Learning | verification screen, for the plain browser as well; the feeds answer 403 | take off |
| Cadence | verification screen, for the plain browser as well | take off |

TRI publications failed in 9 of 13 runs and TSMC in 6, at most 3 in a row. Both are read in the other runs and stay.

The report of gaps:

- A page that could not be opened is a gap only when it sits where dated posts of the same source sit, or where the
  roster says its posts are. This is decided after the whole index is read.
- Listing and marketing pages inside the configured place of the posts are kept out by correcting the roster entry of
  the source: Asana, Dropbox product updates, OpenAI developers blog, Qoder, Stanford SAIL, Stockmark. Stripe is read
  from its official feed, `https://stripe.com/blog/feed.rss`, in place of its index.
- A date on the index is taken from the card its link sits in, not from within a fixed 500 characters. Upstage's English
  posts state their dates about 1,300 characters after the link and are lost today, those of 12-15, 12-16 and 12-18
  among them. A date never comes from a neighbouring card.
- Links to one article under `http` and `https` are one article (Manus).
- A date written in an address without separators is read, as SB Intuitions writes it.
- A post that states no date is still not published on the site. It is named as a gap in the run that first sees it, and
  then no longer keeps its source partial (Qoder, Tencent Hunyuan). The summary of every run still gives the number of
  undated posts of each source that has any, so that a source whose dates are no longer read is seen.

A source not read to the end for 3 days is named in the summary of the run with its reason, so that the next one that
moves is seen. It goes on being asked, so that a recovery is seen too.

Restored after the admission, which had dropped them from ## Constraints of the draft the owner adopted:

- No verification screen is solved, no client is disguised, and certificates go on being verified.
- `radar/site.py` and `.github/workflows/radar.yml` are also touched by run-schedule; this work leaves the hours, the
  starters and the page of runs to it.

## Verification

- Test: first in the lane, on a GitHub runner, each source to be repaired is read from there. One that is refused
  there is taken off, not worked around; Perplexity is judged over several runs. Mistral's page was slow on 12-24, so
  it is also read there within the time limit of the fetcher.
- Test: on saved pages, the repaired readers give the posts and dates the pages state.
- Test: over every address reported as a gap in the 13 logs, no login, contact, pricing or listing page is a gap.
- Test: a post that does not open, in the place of the source's dated posts, is still a gap.
- Test: on saved index pages of every source read from an index, the dates taken from cards agree with those the articles
  state, and no post that was dated before loses its date or gets a neighbour's.
- Test: for Berkeley Sky, the intermediates without a trusted root are refused, on a Python that sets the partial chain
  flag by default as well.
- Test: an undated post is named once, its source is complete in the next run, and the count of undated posts
  still shows it there.

## Preconditions

- Checked on 2026-12-24 from the owner's Mac. What a GitHub runner is answered is known only for the addresses the 13
  runs asked.
- Of the addresses reported as not fetched in the 13 logs, up to 6 a source were looked at. In the 12 sources whose
  index shows dates, all lie outside the directories of the dated links. In 7 the index showed no dates or did not
  answer (Cerebras, GovAI, both of Inception, Liquid AI research, Nous Research, Pika): there the place of the posts is
  known only once the posts are opened, and the lane tests the rule on them.
- A partial source is looked at again over a window of up to 30 days with up to 100 page probes a run
  (`radar/coverage.py`, `radar/sources/org_blogs.py`), so a false gap also costs requests in every run.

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

- Publishing posts that state no date.
- The article limit per run (`item_limit`: OpenAI News, LangChain, Higgsfield and others).
- Adding new sources in place of those taken off.
- Fetching missing certificates at run time, and pausing a failing source by itself.
- Preparing for a certificate issuer Berkeley has not used yet, and warning of sources whose newest post is old: 102 of
  273 sources had no post in any of the 13 runs without failing.

## Follow-ups

- Look at a full run after the landing: no source fails that failed in every run before, and no login or contact page is
  counted as a gap.

## Execution notes

Adopted: investigation source-coverage, adopted on the owner's /inv adopt


Attempt d005b1a55d9d47b18ec0c59db99d4132, 2026-12-24.

Verification item 1, the read from a GitHub runner: run 51590426434, started three times, each on a fresh runner. No
source was refused in any attempt, so all four stay on.

- Mistral Docs Changelog: run 51590426434, read in all three attempts, 8 posts, the newest of 12-21, under 1 s.
- Micron Blog: run 51590426434, read in all three attempts, 2 posts, the newest of 11-30, 20 to 34 s.
- Berkeley Sky News: run 51590426434, read in all three attempts, 8 posts, the newest of 05-11, up to 2 s.
- Perplexity Blog: run 51590426434, read in attempt 1 at 22:01 JST on 12-24, attempt 2 at 00:36 and attempt 3 at
  03:19 JST on 12-25, each time 8 posts, the newest of 12-23, 66 to 68 s.

The other verification, from the Mac: a second full run over a fresh database, without the GitHub accounts, completed
266 of 270 sources; the addresses of the 13 logs that would still be gaps are articles or documentation pages; an
undated post
was named once and stayed counted; a source unread for 4 days was named and one unread for 2 was not; the Berkeley
intermediates without a trusted root were refused on Python 3.14 (flag set by default), with the flag cleared;
`pytest` 61 passed.

Premises found wrong:

- Pages that are not posts (privacy, careers) state dates, so at a site's root "where dated posts sit" let login and
  contact pages through; `not_posts` in the roster corrects the sources where that was seen.
- Berkeley Sky's posts link off the site, so the `blocks` reader reads them. Asana's post links hold no text.
  Perplexity's post pages refuse the plain fetcher, so `render_posts` reads them.
- Many dates the 500-character rule gave index links were a neighbour's.
- One post on the saved Anthropic News index has no card date: its category link, in the posts' directory and in its
  card, ends the card early. Its article states the date.

Attempt 6c706af55f43403dbbd50163790bf7df (review), 2026-12-24.

- Fixed: a page refused in the browser (a Cloudflare challenge) was kept as the post; a Micron post without a date was
  dropped unseen, and is now named once and counted like any other; a locked cache lost every post of a site map source.
  The reading of Mistral's old changelog layout and the link offsets, which nothing used any more, are gone.
- From the Mac, all four repaired sources were read again with the final code: Mistral 8 posts, the newest of 12-21;
  Micron 2, of 11-30; Berkeley Sky 4, of 05-11; Perplexity 8, of 12-23.
- Index dates against the articles' own, on the writer's saved pages: 2177 agree, 220 do not. No post was found
  with a neighbour's date. A few category links (AI21, Amazon Science, Spotify) take the date of the post whose card
  they sit in. In the cards opened by hand, about 40, the date is the post's own, and the article reader took another
  one from the text (an update note, a related post, a month alone).

Attempt 8685be446b4046b3b538d6e09f8fa57b (review), 2026-12-25.

- Fixed: an author, tag or category link took the date of the post in whose card it sits, so the page was published as
  an article and made its directory a place of posts. A date several links reach now goes to one of them. Over the
  saved indexes 44 author, tag, category and navigation links lost a date, and no post did. The index's own address with a query (a filter, a page
  number) is no post either.
- Amazon Science and UK AISI Research now name the place of their posts: with an empty cache, author, category and
  privacy pages were still reported as gaps there. Read live after that, both give posts only and no gap.
- Of the index dates that differ from the articles' own on the investigation's saved pages, 39, each was looked at: 37
  are the date the post's own card states, 2 were Spotify category links, dated by the post beside them, which the first
  item settles.
- Run 51656772797 on a GitHub runner: the plain browser is answered 200 at the first request by the index of all six
  rendered sources, Perplexity among them, and by its posts, so letting a refusal in the browser stand loses none there.
- Not changed: a listing or author page that itself states a date is still published where the roster names no place of
  the posts (Suno, Anthropic, ETH Zurich). It was so before the lane; told to the keeper.

Amended on the agent's reason, with no words of the owner: The admission dropped two lines of ## Constraints of the draft the owner adopted. They go back word for word, under Scope. This is no new decision: the lane needs them so that its reviewer and later rounds judge by the whole of what was adopted.

