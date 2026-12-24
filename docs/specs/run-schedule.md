# run-schedule

## Aim

The jev-radar site is published at the hours it is meant for, about 11:20 and
23:20 JST, and a run that is late or missing is shown. The owner, 2026-12-24,
said 「ok」 to 「決めた時刻に公開する。7日続けて、狙いの時刻から30分以内に終われば達成です。」

The cause the faults share: the hour of a full run is left to GitHub's
`schedule` event, which promises no hour, and nothing in the repository knows
which full run is due, so nothing starts it otherwise and nothing misses it.

## Repository

~/Projects/jev-radar

## Scope

Settled by the owner, 2026-12-24, who answered 「A」 when asked whether GitHub's
wait timer, its punctuality measured first, starts the full runs, and whether
the rest below, shown in short, is settled with it. Points marked (agent) were
filled in by the agent afterwards and shown to the owner. The four findings of
the outer check and the start at 11:10 and 23:10 came in by the owner's 「ok」
of the same day, and by a second 「ok」 the 2-minute bar for the wait timer and
the seven days as the aim's measure instead of a test of the lane.

- The hours: a full run starts at 11:10 and 23:10 JST. radar's own site is
  live about 7 minutes later, near 11:17 and 23:17. The run ends near 11:36
  and 23:36, with the field-news steps, which stay in both. This changes the
  start of the two daily runs that `docs/specs/field-news.md` names (11:20 and
  23:20 JST).
- The start: a small workflow of its own waits on an environment's wait
  timer, which holds no runner, and starts the full run at its hour through
  `workflow_dispatch` with the run's own token. It adds no key and no secret.
  - After each full run, ended well or not, the next one is booked.
  - A wait timer has a fixed length and the time left varies, so the waiting
    is done in steps, each reckoned anew from the clock. Only the last stretch,
    shorter than the shortest timer, may be waited out on a runner. (agent)
  - There is one environment for each length of wait, and a step picks the one
    that fits the time left. They are made once, in the lane, with the
    repository owner's `gh` login on this Mac, not by the workflow.
  - GitHub makes an environment that is named and does not exist, without a
    timer. So each step checks that its environment has the timer it counts
    on, and that the time really passed, before it starts the next. When not,
    it starts nothing more and the run fails, saying why.
  - Each booking, each step and the start of the full run is tried again after
    a passing error (HTTP 5xx, 408, 429, a rate limit, the network), with
    growing waits over about 16 minutes, and the job's time limit leaves room
    for it. Any other HTTP 4xx is final. A start GitHub made although it
    answered with an error leads to no second full run.
  - The waiting jobs set `deployment: false`, so that no wait is written into
    the repository's deployment history; the timer still holds.
  - The waiting runs are outside the concurrency group `radar`, so that they
    hold up no collection. (agent)
- What stands behind it: the hourly runs GitHub still delivers.
  - One that comes at 11:40 or 23:40 JST or later and finds the last due full
    run neither done, running nor waiting in the group does it itself. From
    45 minutes before the next full run's hour on, 10:25 and 22:25 JST, it does
    not, as its run of about 25 minutes would hold up the next one, or keep it
    from being booked: the missed run then stays missing and the next one
    brings what is new. The owner said 「はい」 to this on 2026-12-24, after the
    lane had opened.
  - One that finds the next full run not booked books it.
  - A due full run is done once. A full run counts for the hour due when it
    started at or after that hour's start and before the next one's. One
    started by hand counts the same way. (agent)
  - A full run that failed is tried again once by an hourly run, not more, as
    each full run costs Jev. (agent)
- The two crons of full runs in `radar.yml` go, and with them the trial of
  PR 55. The hourly cron stays.
- The concurrency group `radar` keeps every waiting run (`queue: max`), so
  that an hourly run no longer cancels a full run that waits.
- The site shows when the last full run was published. The reader's browser
  compares it with the hours due, so that a late or missing run is shown also
  when nothing runs at all. A full run is late when it has not ended by 11:50
  or 23:50 JST, and missing when the next one's start comes without it (agent).
  The page 収集状況 lists the full runs due in the
  last 7 days, each with its time, or as late or missing.
- `radar-schedule-probe.yml` is removed.
- The lane first checks the punctuality of the wait timer in this repository,
  shortly, as other repositories' records already show it (Preconditions).
  When it would not let a full run end within 30 minutes of 11:20 or 23:20
  JST, the work stops there and the owner is asked again, a Cloudflare cron
  being the other way.
- The work has reached its aim when, after landing, for 7 days in a row both
  full runs end within 30 minutes of 11:20 and 23:20 JST, read from GitHub's
  record of the runs, and the waits have left no entry in the deployment
  history. The lane does not wait for these days; the agent of this
  investigation puts the check up for the keeper once the work has landed.

## Verification

- Test: Measured first in the lane, a wait timer of each length the work uses, up to
  an hour, starts its job less than 2 minutes late. The longer ones are
  measured by the seven days after landing (## Scope).
- Test: Over generated clocks and run histories: a due full run is started
  once, whichever of the starters come, come late, come twice or do not come,
  the next one is always booked again, and a failed one is tried again once.
- Test: When the last due full run failed or never started, an hourly run that
  comes less than 45 minutes before the next one's hour does no full run, and
  the next one starts at its hour; one that comes earlier does the missed run.
- Test: Against a stand-in for GitHub's answers: a passing error is tried again
  until it succeeds or the waits are used up, a final one is not, and a start
  that was made in spite of an error answer gives one full run.
- Test: a step whose environment is missing, or has no timer or a shorter one,
  starts nothing more and fails.
- Test: a full run waiting behind a running one is not cancelled by an hourly
  run that comes after it.
- Test: In a browser with a set clock: the page shows nothing amiss while the
  last due full run is in time, and says so once it is late or missing, with
  no new build of the site.

## Preconditions

Measured 2026-12-24, with `gh run list` and the runs' jobs and steps:

- Full runs by GitHub's cron started 4.1 to 21 hours late from 12-13 to 12-24.
  The delay varies by hours from day to day, so no shift of the crons holds a
  30-minute window. The trial's three runs ended 09:47, 02:17 and 09:36 JST.
- Full runs started by hand from 12-13 to 12-22, nine of them: radar's job
  began 10 to 49 seconds after the request, once 141 seconds behind another
  run, and the site was live after 5.7 to 6.8 minutes. The three latest ended after 22.9 to 26.2 minutes.
- In a full run of 25 minutes field-news takes 19 to 20, after radar's deploy.
- field-news, 2026-12-24: the owner said in this tab
  「fieldnewsって結局使っていないかもしれない。俺。dropというかこの仕組み自体削除でいい」 and in the tab of
  field-news-makers 「あ、newsはみないがshoppingはみるって感じだ」. That investigation then told on
  the board that the owner confirmed there: the field-news page is kept and
  gets more makers, inside the 20-minute bound and with no added run. It has
  the field-news steps of `radar.yml`; the crons, the cadence step and the
  concurrency block are this work's.
- Hourly runs: 3 to 6 a day arrive of 24, from 12-17 to 12-23.
- This Mac sleeps and wakes in spells during the day, and collecting left the
  owner's PC on 2026-12-05 (`radar.yml`).

Read 2026-12-24 in the documentation:

- GitHub: a `schedule` event can be delayed or dropped under load. A run
  started with `GITHUB_TOKEN` through `workflow_dispatch` is always created.
  A wait timer lasts 1 to 43,200 minutes, is not billed, and is free for a
  public repository. A concurrency group keeps one waiting run by default and
  cancels it for a newer one; `queue: max` keeps up to 100.
- Cloudflare: 5 cron triggers an account on the free plan, set by the
  Worker's configuration at deploy, in UTC. No figure for punctuality is given.

Punctuality of a wait timer, measured 2026-12-24 from the public run records of
three repositories that hold a job in one, 71 waits, from the run's creation to
the start of the waiting job:

- 10 minutes, 49 waits (FortoGraphy/prism-download-manager
  `badge-refresh.yml`, ignatov/intellij-erlang `factory-timer.yml`): 0.05 to
  0.13 minutes over.
- 235 minutes, 22 waits (J-Glitch2502/3dii-u `gamebanana-3ds.yml`): 0.13 to
  0.40 minutes over.

All three start their next run by `workflow_dispatch` with `GITHUB_TOKEN` and
keep `schedule` as the spare. `factory-timer.yml` picks among environments of
several lengths by an input. In ignatov/intellij-erlang one HTTP 500 to a
dispatch broke the chain on 2026-11-25, and nothing ran from 15:35 to 17:03 UTC
(its PR 1657, whose retry this work follows). In GitHub's documentation: a
named environment that does not exist is created without protection rules, only
the repository's owner configures one, and `deployment: false` leaves the wait
timer in force.

A probe in this repository was refused by its git guard, as commits are made
only in an open lane.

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

- The hourly runs stay as GitHub delivers them, 3 to 6 a day.
- The field-news steps and their reading time belong to field-news-makers,
  the sources to source-coverage, and the README to the readme theme.

## Execution notes

Adopted: investigation run-schedule, adopted on the owner's /inv adopt

Lane 386ec7f4-1:

- Code: the schedule logic is `radar/schedule.py`; the wait is `.github/workflows/radar-timer.yml`; `radar.yml`
  books the next full run in its job `book`. It reads back from GitHub the run name, the job names `ready` and
  `radar`, and the step names `full run` and `pages deploy`.
- `radar/schedule.py` uses the standard library alone, as most jobs that run it install nothing. The workflow reads
  the stdout of its `once` and `backstop` as the answer, so whatever else they tell goes to stderr.
- A run is dispatched only when none has its title yet, which names the hour and, for a step, the environment and
  the booking run: so a start made in spite of an error answer is not made twice. A timer's start for an hour that
  had a full run start, a failed one included, does nothing; the second try is left to the hourly runs.
- `backstop` judges by the hour at which the hourly run's job reaches it, not by the hour the run was made: one that
  waited in the group past 10:25 or 22:25 JST does no full run either.
- Titles of the two crons removed still count as full runs, so that one from before landing is not done again.
- `state/full_runs.json` keeps for the site when the full runs published. It travels sealed with the database, so
  what GitHub does not answer once is still known from the run before.
- Environments made 2026-12-24 with the owner's `gh` login and read back: `radar-wait-1m`, `-5m`, `-15m`,
  `-60m`, `-240m`, each with a wait timer of that many minutes.
- Measured 2026-12-24, run 51548033877 (`radar-wait-probe`, on the temporary branch `probe/wait-timer`, since
  deleted), run creation to job start: 1 min started 8 s late, 5 min 8 s, 15 min 7 s, 60 min 8 s. All are under
  the 2-minute bar, and the four waits left no deployment entry. 240 min is left to the seven days.
- The probe was pushed on the owner's word, with the repository's push guard (`remote.origin.pushurl`) cleared
  for that push and for the branch's deletion only.
- Not verifiable before landing: that `queue: max` keeps a waiting full run (read in GitHub's documentation,
  modelled in a disposable stand-in), and that the chain runs on GitHub.
- The chain starts with the first run of `radar.yml` after landing. An hourly run then does the last due full
  run when none counts for it, which costs one full run of Jev.
- The page knows a full run's end only from a build made after that run: a site built by the run itself shows
  its publication time, so a run that published in time and ended after 11:50 or 23:50 shows as late from the
  next build on. The browser judges once, at load.

Amended on the owner's words: はい

