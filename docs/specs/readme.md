# readme

## Aim

README says what runs today: the site delivers, GitHub Actions runs it, at the hours and for the cost its workflow and
logs show.

The cause the faults share: README was written for the radar that ran on the owner's PC and sent its summaries to ChatGPT.
The move to Actions on 2026-12-05 was added as one section beside that text, so delivery, hours and cost stand there
twice or in their old form only.

## Repository

~/Projects/jev-radar

## Scope

Settled by the owner, 2026-12-24, by 「ok」 to the points below, shown in short. Only `README.md` and one test change.

- The opening and the table of layers: the reader reads the site; ChatGPT leaves them.
- Hours, in one place only: the full runs start at 11:10 and 23:10 JST, booked by `radar-timer.yml`; the hourly runs are
  those GitHub delivers, a few a day. For the backstop and the late marks README points to `docs/specs/run-schedule.md`.
  The table of Task Scheduler tasks goes.
- Sending: the section on it (conversations, windows, ways of sending, ChatGPT and Gemini) and the rows of its commands
  go. One sentence stays: nothing is sent, and the sending code and `run-radar.ps1` of the PC are still in the tree.
  What of `radar/digest.py` picks the articles of the site is told under the site.
- Cost: the price per token stays; the cost of a full run and of a day are given with the date they were read, and where
  to read them, the `judged=` line in a run's log. `radar cost` is said to need the database's records, which are not on
  a fresh checkout.
- Setting up Actions: a missing secret fails the run (`RADAR_NOT_CONFIGURED`) rather than ending it quietly, and
  `CLOUDFLARE_AI_TOKEN`, used for the titles, is named.
- The product page (`field-news`) is named: what it shows, that both full runs renew it, that only those the owner allows
  can open it. No address, no count of makers.
- The section on `discover` loses its hour and says that no scheduled run calls it today. source-discovery rewrites it
  when the search moves to GitHub.
- README states no count of sources or makers. The table of sources is left to source-coverage, whose lane changes it,
  but for a word on `theinformation`: its front page is not read on Actions.
- Before it ends, the lane sets each statement of README on delivery, hours, cost and secrets against `radar.yml`,
  `radar-timer.yml` and the log of the latest full run, the first one booked by the timer if it has run by then.
- README holds no key, no private address and nothing of the owner's person; the lane reads it through for this.

## Verification

- Test: the hours of the full runs in README are those of `radar/schedule.py`, and every `radar` command README names
  is one the command line knows.

## Preconditions

Read 2026-12-24, 21:45 JST, with `gh run list`, the logs of the runs since 12-17 and the code:

- No run has been made since run-schedule landed at 21:36, so the chain of the timer has not yet run on GitHub.
- No step of `radar.yml` sends. `sendcheck` in the runs counts 0 conversations, but it sees the database of Actions only:
  whether a task is still registered on the owner's PC cannot be seen from here.
- Jev, by the input tokens in the logs at $0.042 a million: since linux.do was taken out on 12-20 the nine full runs cost
  $0.0001 to $0.0022 each, and no day more than $0.004. Before that a full run cost up to $0.0147 (12-18), so the theme
  file's bound of $0.005 a run does not hold for the whole week.
- `radar/site.py` takes its articles through `radar/digest.py`, so that module is not only sending code.
- `discover` is called by `run-radar.ps1` alone.
- source-coverage's lane changes one line of README, the row `org_blogs`; field-news-makers changes none.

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

- Removing the sending code or `run-radar.ps1`: the owner was not asked.
- The sections on judging, dates and reading official blogs, where they are not about delivery, hours or cost.

## Execution notes

Adopted: investigation readme, adopted on the owner's /inv adopt

Lane a0ad1aaa-1, 2026-12-24:

- README's hours, cost and secrets were set against `radar.yml`, `radar-timer.yml` and the log of run 51470618759,
  the latest full run, still started by the old cron. The first one booked by the timer (23:10 JST) had not run.
  In the review the timer started that run, 51601656106, at 23:10:08 JST; its log was not out when the review ended.
- `radar coverage`, named in README, crashes: `radar/coverage.py` lost `report` in ebb3ffb. Its row is gone from
  README; the code is unchanged.
- The judging section was out of date beyond cost: taxonomy v4 asks `relevance` alone, and the noise bound holds for
  v3 verdicts only. It is corrected, and the token formula is gone.
- The product page is worded without a field or a page name, as the investigation asked on the board (field-news-fields).
- No permanent test, as the lane brief allows none on a Spec's item. A disposable check found the clock times in
  README equal to the full-run hours of `radar/schedule.py` and every `radar` command it names known to the command
  line.
