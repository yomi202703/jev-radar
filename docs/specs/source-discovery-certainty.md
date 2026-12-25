# source-discovery-certainty

## Aim

The weekly search adds the companies it finds by itself, none whose site is not the company's own, and what it reads from
each are its posts. Until now it only lists them, as `config/discover.json` holds no certainty:
docs/specs/source-discovery.md left the model and the certainty to a measurement after its landing. This work sets them
from that measurement, and by this completes that Spec's Scope items on the models and on the certainty.

What it added in earlier times shows a second way to be wrong: on the right site it took category, legal, product and tag
pages for the posts. The cause: `discover._post_dir` takes the directory with the most dated pages, whatever it holds.

## Repository

~/Projects/jev-radar

## Scope

- `config/discover.json`: `subject_model` and `site_model` stay the model that translates the titles, and `certainty`
  becomes 0.5.
  - The subject: this model names the parties to the money or the acquisition in the call that reads the names, at no
    further cost. Clef, as the search asks it, says only whether the headline tells of money, so every company named in it
    would become a lead, investors and suppliers too.
  - The site: this model picked no wrong site. Clef picked one. Clef-flash picked none either and costs less, but the search
    needs this model in any case, and a second one is a second that can be withdrawn.
  - The certainty: every right pick of the measurement passes it. A higher one rests on no figure, as no wrong pick of this
    model was seen, and might hold back right ones. It is a weak guard, as the model states the number itself, and README
    does not call it more: what keeps a wrong site out is that the model may pick none.
- The certainty of the pick is kept with each company added, and 収集状況 and the search's report show it, so that a wrong
  pick, should one come, can be held against the right ones.
- The place of the posts on a site without a feed (`discover._post_dir`): a directory is taken only when it lies beneath the
  index's own path, the bare site aside, or its path carries a word that names posts, as the index paths the search tries
  do. One whose path has a word that names a listing (by category, tag, topic, author, page or archive) or legal pages, or
  a part that is a year or a month, is never taken, a word for posts beside it or not: the first hold no posts, the last
  none of the next month. Words are whole ones, parted by slashes, hyphens and underscores. Among those left the one with the most dated posts wins, as today. A site that
  leaves none is listed with the reason, as one without dated posts is today.
- README's section 追うソースを増やす says what the place of the posts must be and which model and certainty are set, and
  keeps what `null` does.

## Verification

- Test: with the committed `config/discover.json` and a stand-in for the model, a pick at or above the certainty whose site
  gives a live feed is added, and one below it is listed with its certainty and not added.
- Test: a candidate listed while no certainty was set is judged again by the next search and can be added.
- Test: an added company's certainty stands in the state, in the report and on 収集状況; a company added without one is
  still shown.
- Test: on the 151 saved indexes, with the reader as it stands on main when the lane starts, no person, tag, topic, category,
  legal, product, documentation or archive directory is taken, nor one of a single month or year; the search takes a place
  on at least 95 of them.
- Test: what README's section says of the models, the place of the posts and the certainty agrees with `config/discover.json`.

## Preconditions

- Measurement on GitHub, run 51729477882, 2026-12-25, on `config/discover_measure.json`:

  | model | site, 19 cases: right / wrong / none, neurons | subject, 38 headlines: right / missed / false, neurons |
  | --- | --- | --- |
  | gemma-4-26b-a4b-it (translates the titles) | 15 / 0 / 4, 94.2 | 37 / 1 / 0, 34.6 |
  | clef | 15 / 1 / 3, 237.2 | 38 / 0 / 0, 99.6 |
  | clef-flash | 15 / 0 / 4, 37.6 | 36 / 2 / 0, 15.8 |

- The keeper showed the owner this result on 2026-12-25 at 14:16 JST, as docs/specs/source-discovery.md asks before the
  model and the certainty are set. The owner settled neither, so both are the agent's choice.
- The run printed the certainty of no single pick, only that all 15 right ones of each model reach the one it proposes. For
  the translation's model that is 0.5, the lowest the code proposes.
- One of the headlines on money names no company, so a model that answers with names can only miss it. The log does not say
  which headline was missed.
- The place of the posts, tried on 2026-12-25 without the network on the 151 indexes and the pages behind them that
  source-coverage-articles saved (`_dev/explore/source-coverage-articles/evidence/`; the trial and its results are in
  `_dev/explore/source-discovery-certainty/evidence/`, and `ok` in `trial.py` there holds the words tried):
  - today's rule takes a place on 116 of them, 9 of which hold no posts: persons (twice), tags, topics, a legal page,
    solutions, an archive and two of documentation;
  - with the reader of lane c1570d11-1 (68b7660), which refuses many listing pages, it is still wrong on these, and takes
    Spotify's categories too. That lane repairs the entries of Spotify, Particle and Nscale, and does not change
    `radar/discover.py`; this work does not rest on it;
  - the rule of this Spec, without its part on years and months, takes 104 with main's reader and 102 with that lane's,
    none of them one of these. It gives up the real places of OpenAI Research (`/index/`), of Anthropic's alignment blog
    (a year) and of MIT CSAIL Alliances. One it takes, ETH Zurich's, is of a single month.
- Of the 22 sources read from an index that the search once added by itself, Spotify, Particle, Nscale and Cadence had a
  place without posts.
- Beside the certainty stand the guards of docs/specs/source-discovery.md: a live feed or dated posts on the site, at most
  10 companies a week, and the taking off for good.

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

- A second measuring run: the owner's word covers one.
- The other rules of the search: its interval, its entries, its limits and the way it looks for a feed.
- The entries already in `config/org_feeds.json`.

## Execution notes

Adopted: investigation source-discovery-certainty, adopted by its agent, as AFK mode was at full for it

Lane cad60e1c-1, 2026-12-25:

- Choices within the Scope: a year is looked for as a word, a month as a whole part of the path (a number 1-12 or an
  English month name), as month names are also words. The legal words are legal, privacy, terms and cookie. The bare site
  is the picked site itself as the last index tried, also when its address has a path.
- The 151 saved indexes, without the network: base takes 116, the lane 103, none a person, tag, topic, category, legal,
  product, documentation or archive directory by its path, none of a month or year. It also gives up SB Intuitions'
  archive and Spotify's month.
- A premise that does not hold by content: two of the 103 pass the path rule and yield only listing pages among their
  dated pages. Uber's `/us/en/blog/` yields its category pages; BAIR's `/blog/` yields `archive`, `about` and `page2`.
  Base takes both too. The rule picks a directory and does not judge the pages that sit directly in it.
- Tried again after main d0b9afe was merged in, with its reader: a place on 101 of the 151, none of a kind the Spec
  refuses.
- Not run: the search with the real model.

