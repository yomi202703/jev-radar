# source-discovery

## Aim

Rising companies the radar does not follow are found and followed by the scheduled runs on GitHub, so that they are not
missed again. The owner, 2026-12-24, asked 「逆に最近勢いあるのにこちらが拾っていない企業ってあるの？」 and answered 「はい」
to repairing the two causes first and adding the missing companies after.

The cause the faults share: the search was built around the owner's old PC. It is started there only, and it asks a
signed-in ChatGPT for the names in the headlines and for every official site. The collecting moved to GitHub on
2026-12-05 and the search did not. Beside it, a name on the roster passes for followed whether or not anything is read
from the company.

## Repository

~/Projects/jev-radar

## Scope

Settled by the owner, 2026-12-24, by 「はい」 when asked whether to go on with these: a headline on money raised, a
valuation, revenue growth or an acquisition makes a company a lead at once, one being enough, and other subjects keep the
present rule; the search weekly on GitHub; Workers AI in place of ChatGPT, its use measured first; OpenRouter's list of
providers; followed means read; what was added and what was not, with the reason, on 収集状況, where one can be taken off;
the missing companies added in this work. At most 10 companies a week, as today. Points marked (agent) were filled in by
the agent and shown to the owner. Seven findings of the outer check came in by the owner's 「ok」 of the same day, which
also left out a web search service for finding sites. On 2026-12-25 the owner settled, by 「123全部OK.」 to the keeper's
question whether plan A holds, that the work lands first with the search adding nothing by itself, and that Workers AI is
measured after the landing: its token is on GitHub only and a lane's hosted run may use no secret.

- The start: the search is a step of the hourly run in `radar.yml`, after radar's deploy and before the seal, once 6 days
  have passed since the last search. Agreed with run-schedule on the board, 2026-12-24:
  - it is skipped in a run that collects all sources, and when the step would begin less than 45 minutes before 11:10 or
    23:10 JST;
  - it has a hard limit of 20 minutes, and a failure or a timeout does not fail the run. What it had found by then is
    either kept whole or not at all, and a search that did not end is tried again in a later hourly run;
  - it stands before the step with which run-schedule books the next full run, and leaves the crons, the cadence step and
    the concurrency block alone. The lane of run-schedule, 386ec7f4-1, changes `radar.yml` too: this one builds on it.
- The names, without ChatGPT:
  - headlines the radar already collects: Workers AI, which already translates the titles, reads off the companies and
    whether the headline tells of money raised, a valuation, revenue growth or an acquisition. Such a headline from an
    edited news source makes the company a lead at once; otherwise the present rule stays, 4 items from 2 sources in 28 days;
  - the leaderboards that can be read, as today;
  - OpenRouter's public list of providers, without its placeholder entries.
- The models: the model that translates the titles is measured beside Cloudflare's decision model Clef on the subject of a
  headline and on whether a site is the company's, Japanese and Chinese headlines among them, and the better is taken.
  This is measured once after the landing, by a workflow of its own that is started by hand only and neither collects,
  publishes nor changes the state; `radar.yml` has no part in it. The lane makes that workflow and the set it measures on.
- Until a certainty is set, the search lists what it finds on 収集状況 and adds nothing. The result of the measurement is
  shown to the owner before the model and the certainty are set, by a second small change. What it is to show: on companies
  whose site is known, how often the pick is right, wrong or none, and the neurons used. The certainty is one with which
  no wrong site is taken.
- Every reply is checked for its form, and one that does not hold it is not used. A model that is withdrawn or does
  not answer shows on 収集状況 as a search that failed, not as a week without finds.
- The official site (agent): from the host of the policy addresses in OpenRouter's list, else from Wikidata and a guess
  by a model beside each other. Each is a lead only, and that the page carries the name is not enough, as other companies carry it too. The model
  is given the headline or other evidence and the pages' own text, and picks one of the candidates or none in a single
  question. Below a certainty set from the measurement the company is listed, not added.
- Wikidata is asked for fewer than 10 names a minute, the limit for a client that gives no contact, and the sites are
  fetched for many at once. No contact and no address of the project is sent.
- As today, a company is added only when its own site gave a feed or dated posts of the last 180 days.
- Followed means read: a name on the roster counts as followed only when the company it belongs to has a source that is
  switched on, in `config/org_feeds.json`, `config/feeds.json` or `config/github_orgs.json`. In the two collective
  entries (推論スタック, 開発ツールベンダー) each name counts for itself. The entries `and` and `research` are taken off.
  A company whose sources were all switched off with a reason is not proposed again: it is listed with that reason.
- Where it is kept (agent): what a run adds is kept in the sealed state, not committed, so the workflow gets no right to write to the repository.
  The page 収集状況 lists what was added, by what evidence, and what was found and not added, with the reason. One can be
  taken off for good by a run started by hand.
- The companies told missing on 12-24, and Groq, are added in the lane by hand, outside the 10 a week (agent):
  - by feed: Databricks, Snowflake, CoreWeave, Discovery Loop;
  - by their index of posts: Baseten, Exa, World Labs, Prime Intellect, Mercor, Groq, Physical Intelligence;
  - Goodfire by its research page on goodfire.com, from the list of posts the page carries as JSON (`gf-posts`), without a
    browser;
  - Glean by its blog, once the reader knows the date its posts state in the meta field `publish_date`.
  One that GitHub is refused is left out with the reason written.
- README's section 追うソースを増やす is rewritten to what runs after the landing: when the search runs, where it takes the
  names from, what a company must meet to be added, and how one is taken off. Added by the owner's 「ok」 of 2026-12-24.
- The lane starts after source-coverage has landed: both change `config/org_feeds.json`, and the dates read from an index
  and the sitemap reader, which the new entries may rest on, come from there.

## Verification

- Test: Measured first in the lane, on GitHub: which leaderboards answer is written down, and the search ends within its 20
  minutes with a stand-in for the model.
- Test: by the search's own count, Workers AI uses no more than the translation leaves of the 10,000 neurons a day that are
  free.
- Test: while no certainty is set, the search adds nothing and lists its candidates on 収集状況.
- Test: the measuring workflow starts by hand only, and neither collects, publishes nor changes the state.
- Test: over the collected headlines of the last 28 days, the search proposes the companies told missing that they name.
- Test: a name whose company has no source is proposed; a product name of a followed company is not.
- Test: a company whose sources were switched off with a reason is not proposed.
- Test: the sites of other companies that Wikidata gives for Mercor and Exa are refused, and nothing is added without a
  live feed or dated posts.
- Test: each company added in the lane gives at least one dated post, read from a GitHub runner, or has its reason written.
- Test: a reply of the wrong form and a withdrawn model add nothing, and the second is shown as a failed search.
- Test: with a certainty set, a pick below it is listed and not added.
- Test: a search that is cut off or fails leaves the run successful, the state readable and the search still due.
- Test: what README's section says of the interval, the entries, the limits and the taking off agrees with the workflow and
  the code.

## Preconditions

Measured 2026-12-24 from the owner's Mac, whose network timed out on several sites; what GitHub is answered is not known.

- Roster: 104 names in `config/orgs.json` match no organisation or source name in `config/org_feeds.json`. Most are
  product names of followed companies. Databricks and Groq have no source; Vercel's blog is read through `config/feeds.json`.
- The published timeline of about 30 days holds headlines on money or growth for Baseten, Exa, CoreWeave, Snowflake and
  Databricks, and names Glean and Mercor. It names neither Physical Intelligence, Discovery Loop, Goodfire, World Labs
  nor Prime Intellect. Baseten, Exa and Glean have one headline each, so 4 items from 2 sources would miss them there.
- OpenRouter's list of providers (137) needs no key and gives most providers' own addresses, Baseten, CoreWeave,
  Databricks, Groq and Prime Intellect among them. 86 of the 137 match nothing followed.
- Leaderboards: OpenRouter's models gave 13 developers not followed, Artificial Analysis 58. arena.ai answered a
  verification screen. Design Arena timed out in two tries. Artificial Analysis alone took 263 seconds.
- Wikidata, 15 names: the right site for 6 (Discovery Loop, Physical Intelligence, World Labs, Prime Intellect, CoreWeave,
  Databricks), only sites of others of the same name for 3 (Mercor, Exa, Snowflake), none for 6 (Baseten, Goodfire, Glean,
  Decagon, Fireworks AI, Cartesia). Asked quickly it answered 429; with 6.5 seconds between names it refused none of 7.
- OpenRouter's list has no field for the official site; 9 of the 137 give no address at all.
- Feeds found live: Databricks, Snowflake, CoreWeave, and Discovery Loop, whose newest post is of 12-02.
- Dated posts read with the present reader from the blog index, newest: Baseten and Exa 12-23, Mercor 12-22, World Labs
  12-21, Prime Intellect 12-18, Physical Intelligence 12-16, Groq 12-02. Physical Intelligence gave 2 in 180 days, fewer
  than the 3 the feed finder asks for, so the search alone would not have added it. It and Mercor had answered 429 and
  403 to an earlier request the same day.
- Goodfire's research page shows no posts without a browser but carries 76 as JSON with dates, the newest of 12-23.
- Glean: the present reader found no dated post. The 3 posts opened state a date in the meta field `publish_date`, in one
  of them months from the date the page's script gives as published.
- Workers AI has not been tried on this task: its token is only on GitHub. Cloudflare's documentation, read 12-24: Clef
  returns a probability for each allowed answer, input 21,818 neurons per million tokens, Clef-flash 3,455, the
  translation's model 9,091 and 27,273 for output; a reply in a given JSON form is not guaranteed; models are withdrawn.
- arXiv 2405.16884 (abstract) finds selecting among candidates better for matching than judging pairs one by one. Netcraft
  (2025) found 34% of the addresses a model gave for 50 brands were not the brand's.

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

- The sources that fail in every run (source-coverage) and the hours of the runs (run-schedule).
- Asking ChatGPT, which the goal gave up.
- Solving a verification screen or disguising a client: a leaderboard or a company site that refuses is left out and listed.
- A web search service for finding official sites: it needs an account and a key and may cost money.

## Follow-ups

- Look after the landing: the search has run in two weeks in a row on GitHub, and no full run was late because of it.

## Execution notes

Adopted: investigation source-discovery, adopted on the owner's /inv adopt

Lane ceee1f31-1, 2026-12-25.

- Workers AI is not measured: a hosted run may use no secrets, so nothing in the lane reaches it. `config/discover.json`
  holds no certainty. `measure-models.yml` measures and has not been run. Its command, run on a clean checkout against a
  stand-in, printed right, wrong, none and neurons for each model on the sites, and right, missed, false and neurons on
  the headlines. The request forms, the neuron use and whether the search fits beside the translation are unchecked
  against the real service.
- While no certainty is set, what was judged is kept in the state and judged again once one is set, also when its
  headline has left the 28 days. A company with a policy address is not asked of Wikidata or of the guess.
- The hosted runs named below are deleted from GitHub once their logs are saved. The logs are in
  `~/Projects/jev-radar/_dev/farm/rounds/ceee1f31-1/round-1/w-ceee1f31-r1-62984ff2b0bb-9213d3a764db4263813f5750d83c7275/scratch/hosted-logs/`.
- Leaderboards on GitHub: run 51681854023 read 11 pages of Artificial Analysis and OpenRouter's models, no board of
  arena.ai and none of Design Arena, which has moved to intelligence.ai; the old pattern said nothing of it. Run
  51687942621, after the repair, read 11 pages, 36 boards of Design Arena and OpenRouter's models in 151 s. arena.ai
  timed out in run 51684508053.
- Run 51681854023, real leaderboards and sites with a stand-in model: the whole search took 538 s, before the Design
  Arena repair and the two changes above. A search cut off at its step limit left the state unchanged and readable, the
  database sound, the search still due and the job successful.
- Added sources as run 51681854023 read them (dated posts of 180 days, at most 8 a source; newest post):
  - Databricks 8, 2026-12-23
  - Snowflake 8, 12-22
  - CoreWeave 8, 12-24
  - Discovery Loop 2, 12-02
  - Baseten 8, 12-23
  - Exa 8, 12-23
  - World Labs 7, 12-21
  - Prime Intellect 8, 12-18
  - Mercor 8, 12-22
  - Groq 3, 12-02
  - Physical Intelligence none: HTTP 429, as again in run 51684508053 on its blog and robots.txt; its entry is switched
    off with that reason
  - Goodfire 8, 12-23
  - Glean 8, 12-18
- Run 51681854023, the public timeline's 28 days (titles only) with a stand-in that reads names without fault:
  Databricks, Snowflake, CoreWeave, Baseten and Exa are proposed from headlines. Mercor and Glean are named and not
  proposed: no headline on money, and fewer than 4 items. snowflake.com's home page was not read there and answered 403
  to the owner's Mac once, so the search may fail to add Snowflake by itself.
- Wikidata's limit for a client without contact counts requests, 10 a minute, so 6.5 s stands between requests and the
  claims of one chunk of names come in one. In run 51681854023 it gave only others' sites for Mercor, Exa and Snowflake.
- A company taken off is not proposed again under its name with a common ending added or dropped, nor from the site it was
  read from. This, and the shortened feed finder, came after the hosted runs and were checked on the owner's Mac only.
- The allowance is checked before each model call that looks for a site, against the dearest call of the search so far.
  When it does not fit, the search ends as a normal one; a company not yet asked about is listed as not looked at and is
  not marked as tried.

Amended on the owner's words: 123全部OK.

Amended on the agent's reason, with no words of the owner: For Exa and Mercor Wikidata gives only the sites of others of the same name, so a guess asked only when Wikidata gives nothing would never be shown and they could not be found. The guess stays a lead only: the model must pick it from its page's own text at the certainty set, and the site must give a feed or dated posts. The owner was told of it on 2026-12-25 and has not answered on it.

