# source-discovery-pages

## Aim

What is read from a company the search adds is its posts, what stands of them on the site is about AI, and the companies it
adds are those the news of money is about.

The cause the faults on pages share: the search chooses the place of the posts by its path and counts the dated pages in
it, and neither it nor the reader asks whether a page that sits directly in that place is itself a listing. One entry it
once wrote, a16z's, names a place that holds podcasts alone.

The first search with the real model showed a second fault, of another cause: the model is asked for the parties to the
money, so those who only put money in take places among the 10 a week. And as most of the ten it added are no AI companies,
a third shows: the posts of an official source stand on the site whatever they are about, unless its entry says otherwise.

## Repository

~/Projects/jev-radar

## Scope

- What is no post in a place the search chose. A page that sits directly in it is no post when one of these holds:
  - the last part of its address is, as a whole, a word that names a listing or a legal page (those of
    `discover.NOT_POST_WORDS`, and `all`), or the word page with a number joined to it. A number alone names a post on some
    sites and is none of these;
  - it states no publication metadata, as the reader reads it today, the date of a page as a whole included, and links to
    pages beneath its own address on the same host. A link to a file is no such page.
- The rule holds in the search, before it counts the dated posts of a place and chooses, and at every later reading of an
  entry that carries both `auto` and `post_dir`, those the search has already added among them. It does not hold for the
  other sources: on them real posts link to pages beneath themselves. The version of the reader's rules (`RULES`) stays, so
  that no source is read back because of this work.
- a16z (`s_auto_andreessenhorowitz` in `config/org_feeds.json`): the index is https://a16z.com/news-content/, the places of
  the posts are the root, `/announcement/`, `/newsletter/` and `/podcast/`, the pages at the root that the index links as
  its sections are named in `not_posts`, `/jobs` among them, and `lookback_days` is 30, as a changed entry is otherwise read
  over the last 4 days only.
- Only posts on AI stand on the site from what the search adds and from these older entries:
  - an entry the search keeps in the sealed state is read as carrying `ai_only`, the ten already in it too; the state is not
    edited. An entry in `config/org_feeds.json` carries it only where it is written, as The Information, which the search
    once added, is press;
  - it is written on the older entries of the search that are broad: Andreessen Horowitz, Asana, Cisco, DigitalOcean,
    Dropbox, HubSpot, OCP, Palo Alto Networks, precisely, Sequoia, spotify, Stripe, Uber and Unity; and on Hi3D,
    an AI company whose blog is largely comparisons and guides for search engines;
  - a full run gives the mark to the stored posts of every source that carries it, so that those stored without it are
    held to the same gate. Their rows stay.
- The question on the headlines (`Models.read_headlines`): the companies named under money are those that raise money, are
  valued, grow in revenue, buy or are bought. Those that put money in, lend it or advise on it are not named, nor is a
  description that is not a company's name. An answer kept from the question as it was is not used: its headline counts as
  not yet read and is asked again.
- The search's report names, for each company added by an index, the place of its posts, so that it can be held against the
  site from the log.
- README says, in its section 追うソースを増やす, what page in the place is no post, which companies of a headline on money are
  taken and that only posts on AI are shown from what the search adds, and, where it explains `ai_only`, the same.

## Verification

- Test: on the 151 saved indexes, no place the search takes yields only listing pages, and at least 100 are
  taken, the 99 real ones of today among them.
- Test: on the saved pages, the reader gives for the entries that carry `auto` and `post_dir` every real post it gives today,
  and none of the listing pages of the rule.
- Test: a source without `auto` is read as before, a post that links to pages beneath itself among them.
- Test: a16z, read live with an empty database over 30 days, gives articles from the root, announcements and newsletters, each with its
  day, and no section, jobs, category, book or podcast-series page.
- Test: over a database holding posts of a company of the sealed state stored without the mark, one full run leaves on the
  built site those that pass the gate on AI and no others, and keeps the rows; the same for an entry of the roster newly
  marked, while The Information's posts stand as before.
- Test: with a stand-in for the model, the question on the headlines carries the rule on who is named, and a reply that
  names no company under money makes no lead; a headline whose answer was kept from the earlier question is asked again.
- Test: the report of a search names the place of the posts of each company added by an index.
- Test: what README says of these agrees with the code.

## Preconditions

- The evidence is in `_dev/explore/source-discovery-pages/evidence/`; the saved indexes and pages are those of
  docs/specs/source-discovery-certainty.md.
- Today's code takes a place on 101 of the 151 indexes. Two yield only listing pages: Uber's, 8 category pages, and
  BAIR's, its archive, its page 2 and its page about the blog.
- The rule was tried on the 97 of the 151 indexes that link a page it could mark (`rule.py`, `rule.txt`); on the others it
  changes nothing. It changes three: Uber's place now yields 8 posts, BAIR's is taken no more, as its posts lie in
  directories by year, and Suno's gives a post in place of its page of all posts. No post is lost. So 100 places are
  taken, and none of them yields only listing pages.
- Over all 3,643 saved pages the second half of the rule marks real posts too, OpenAI's system cards and posts of
  Anthropic's alignment blog among them, so it cannot hold for every source. The first half alone would miss Uber's.
- Every post of a16z links to a page beneath itself, by a link its template leaves unfilled, and its newsletters state no
  date but that of the page as a whole. A stricter reading of the metadata would drop them.
- a16z, read live on 2026-12-25 with the entry of this Spec over 180 days: beside the podcasts 26 pages, 13 of them
  announcements, 2 newsletters and 11 articles at the root, all of them posts. Without `not_posts` a16z.com/growth and
  jobs.a16z.com/jobs came too. Its feed answers 404.
- The first search with the real model, run 51775640587 on 2026-12-25, 20:11 to 20:21 JST: it ended within its limit and
  used 1,876 neurons. It added 10 companies, each at a certainty of 1.00. Held by hand against their sites the same
  evening, all 10 sites are the companies' own, and the pages read from them are posts: 8 by the search's own code from the
  owner's Mac, Plaid and Anyscale by looking at their feeds.
- 3 of the 10 were in the news as those who put money in: Morgan Stanley, General Catalyst and Coatue.
  docs/specs/source-discovery-certainty.md took this model because it would leave investors out; that does not hold. 256
  leads were left for later weeks.
- `digest._rows` exempts official posts from the gate on AI, a relevance of 0.30, unless their source carries `ai_only`, and
  `discover._entry` never writes it. On the published site as source-coverage-articles saved it (`site-items.json`, which
  holds each item's relevance), below the gate stood 25 of Unity's 34 posts, 20 of Cisco's 25, 8 of Stripe's 10, 7 of Palo
  Alto Networks' 10, 7 of precisely's 15, and none of LangChain's 41 or LiteLLM's 23.
- Of Hi3D's 25 posts there 17 stood below the gate, none of them an announcement of its own; its new model stands at 0.56.
  Higgsfield's entry stays as it is: among its 45 of 80 below the gate stand a product of its own and news of the company.
- The headlines on money are not to be held to that gate: Snowflake's revenue growth stands at 0.08, CoreWeave's sale of
  equity at 0.19 and Decagon's valuation at 0.28, beside AppLovin at 0.09 and Circle at 0.07.
- The search keeps the answer for each headline in `headline_reads` and does not ask it again while it is in the 28 days.
  The first search read 2,190 of 2,593 headlines and used 1,876 neurons in all, so reading them again fits the free share.
- The new question cannot be measured before the landing: the model is reached from GitHub only, a hosted run may use no
  secret, and the owner's word covered one measuring run, which has been made.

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
- No collection run and no search is started by hand, and nothing is deployed by hand.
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

- A second measuring run.
- Taking off a company already added: it bars the company for good, and is the owner's.
- The path rule of the place, the certainty, the models, the limits and the order of the leads.
- Entries other than those the Scope names.
- A gate on AI for the headlines that make a company a lead.

## Follow-ups

- The keeper reads the next search, due 6 days after 2026-12-25: whether a company that only put money in is still added.

## Execution notes

Adopted: investigation source-discovery-pages, adopted by its agent, as AFK mode was at full for it

Lane 6bd9959f-1, 2026-12-26:

- The verdict on a page is kept per address in the table `listing_checks` and asked once; a stored
  post of a chosen entry is asked too, the index linking it or not. A page that cannot be fetched is
  left as before.
- A page not yet asked is neither counted nor shown, and one found to be a listing does not use up
  the limit on pages opened, so a search may open more than 15 pages of a place full of listings.
  Without the second, Uber's place yielded 5 posts, not the 8 of the Preconditions: the trial counted
  the last three on the index's date without opening them.
- On the 151 saved indexes: 101 places before, 100 after. BAIR's alone is taken no more, Suno's gives
  a post in place of its page of all posts, Uber's yields 8 posts. The reader gives the same posts as
  before for each entry with `auto` and `post_dir`.
- a16z read live with an empty database over 30 days: 32 items, 14 podcast episodes, 8
  announcements, 2 newsletters and 8 articles at the root.
- Each row of `headline_reads` names the version of the question it answers
  (`discover_ai.HEADLINE_QUESTION`), to be raised when the question changes. A row of an earlier
  question has none: it is not used, and the new answer takes its place.
- The new question was not put to the real model (Preconditions).

Amended on the owner's words: はい。 (to the question: 前の質問への答えは使わず、その見出しを新しい質問で聞き直す、という1点を書き足してよいですか？)

