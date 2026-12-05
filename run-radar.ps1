# jev-radar scheduled run. Registered with Task Scheduler; see README.md.
#
#   -Cadence fast   linux.do and the other fast sources  (hourly)
#   -Cadence slow   HuggingFace papers and the other daily sources          (daily)
#
# Both cadences run the full pipeline (collect -> classify -> cluster), so the
# hourly sources are judged without waiting for the daily one. (The dashboard
# render that ended each pass was removed on 2026-09-29.)
#
#   -Digest         after the run, post one ChatGPT conversation per company
#                   that moved in the last -DigestHours hours. Twice a day:
#                   the 7:30 pass and the 19:30 one. Items already delivered
#                   are excluded by `deliveries`, so the second pass carries
#                   what arrived since the first and nothing else.
param(
    [ValidateSet("fast", "slow", "all")]
    [string]$Cadence = "all",
    [int]$Days = 3,
    [switch]$Digest,
    [int]$DigestHours = 24,
    # How many items a company needs before it is worth its own conversation.
    # 1 sends every company that moved. The tail is companies with a single
    # item, which is a short conversation rather than a wasted one; raise this
    # if the daily batch gets too long to sit through.
    [int]$DigestMinItems = 1
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$log = Join-Path $root "state\$Cadence.log"
$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"==== $stamp  cadence=$Cadence ====" | Out-File -FilePath $log -Append -Encoding utf8

# One run at a time, across cadences. The hourly and the daily pass overlap by
# design once a day, and both drive a browser on the same profile directory,
# which two browsers cannot hold at once. Task Scheduler's own guard is per
# task, so it does not see the other one. A run that arrives while another is
# working gives up rather than queues: the next hour comes round soon enough,
# and the one already running covers the same sources.
#
# This guards the run, not the profile, and the name says which - they were the
# same name until 2026-09-27 and it cost a night's delivery. `radar/lock.py`
# grew a probe for "is another process on the profile", which a child process
# answers by looking at the mutex; with one name, every scheduled run saw the
# mutex its own parent was holding, raised ProfileBusy in collect, and exited 1
# before reaching the digest below. Eight runs failed in a row. The profile
# itself is locked by the Python that opens the browser, which is the only
# process that knows when it is done with it.
$mutex = New-Object System.Threading.Mutex($false, "Global\jev-radar-run")
try { $got = $mutex.WaitOne(0) }
catch [System.Threading.AbandonedMutexException] {
    # The previous holder died without releasing. The lock is ours and the work
    # still needs doing; the crash is already in its own log.
    $got = $true
}
if (-not $got) {
    "SKIPPED: another jev-radar run is in progress" |
        Out-File -FilePath $log -Append -Encoding utf8
    exit 0
}

# `$ErrorActionPreference = "Stop"` turns the first line Python writes to stderr
# into a terminating error, which aborts the pipeline before Tee-Object sees the
# rest. So a crash used to be logged as `FAILED: Traceback (most recent call
# last):` and nothing else - the eight failed runs on the night of 2026-09-27
# recorded exactly that, and the cause was unreadable from the log. The exit code
# says whether it failed; the log is for reading why.
$ErrorActionPreference = "Continue"
& "$root\.venv\Scripts\python.exe" -m radar.cli run --days $Days --cadence $Cadence 2>&1 |
    Tee-Object -FilePath $log -Append
$runExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($runExit -ne 0) {
    "FAILED: radar.cli run exited $runExit (詳細は直前の行)" |
        Out-File -FilePath $log -Append -Encoding utf8
    $mutex.ReleaseMutex()
    exit 1
}

# The events file keeps about a day and a half (radar/events.py trims it), so
# each hour is folded into state/jev-cost-hourly.json while it is still
# whole. Reads files only; no Jev call. `radar cost` reports from both.
$ErrorActionPreference = "Continue"
& "$root\.venv\Scripts\python.exe" -m radar.cli cost --archive 2>&1 |
    Out-File -FilePath $log -Append -Encoding utf8
$ErrorActionPreference = "Stop"

# The run lock ends here, before the delivery. Until 2026-09-30 it was held
# through the digest, and on that morning the delivery ran from 07:39 to past
# 16:50 (an OpenAI incident, then a widened send gap that never narrowed), so
# all nine hourly passes from 08:00 to 16:00 logged SKIPPED and collected
# nothing. An hourly pass may now start while a delivery holds the browser
# profile: `radar run` then collects every source that needs no browser and
# leaves linux.do and the other browser sources to the next pass.
$mutex.ReleaseMutex()

# Deliveries do not overlap each other: the evening pass arriving while the
# morning one is still sending would put two browsers on one profile. The
# later one gives up; what it would have sent is still undelivered, so the
# next digest window carries it.
if ($Digest) {
    $deliver = New-Object System.Threading.Mutex($false, "Global\jev-radar-deliver")
    try { $gotDeliver = $deliver.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $gotDeliver = $true }
    if (-not $gotDeliver) {
        "DIGEST SKIPPED: the previous delivery is still sending" |
            Out-File -FilePath $log -Append -Encoding utf8
        exit 0
    }
    try {
        # The delivery opens Chrome on the profile, sends every conversation in
        # one visit, and closes it again, so the profile is free by the time
        # this returns.
        $ErrorActionPreference = "Continue"
        & "$root\.venv\Scripts\python.exe" -m radar.cli digest --hours $DigestHours `
            --min-items $DigestMinItems --send --cdp 2>&1 |
            Tee-Object -FilePath $log -Append
        $digestExit = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($digestExit -ne 0) {
            # A failed delivery is not a failed run: the items are judged and
            # the prompts are on disk under out/digest.
            "DIGEST FAILED: exit $digestExit (詳細は直前の行)" |
                Out-File -FilePath $log -Append -Encoding utf8
        }
    }
    catch {
        "DIGEST FAILED: $_" | Out-File -FilePath $log -Append -Encoding utf8
    }

    # Weekly, on the morning pass: look for organisations the radar does not
    # follow (leaderboard developers, names in the data, a ChatGPT question)
    # and add the ones whose own site answers with a feed. `radar discover`
    # skips itself until six days have passed, so calling it every morning is
    # what makes it weekly. It opens the same Chrome profile, so it stays under
    # the delivery lock. No Jev call. A failure is logged and fails nothing.
    if ($Cadence -eq "slow") {
        $ErrorActionPreference = "Continue"
        & "$root\.venv\Scripts\python.exe" -m radar.cli discover --send 2>&1 |
            Tee-Object -FilePath $log -Append
        if ($LASTEXITCODE -ne 0) {
            "DISCOVER FAILED: exit $LASTEXITCODE" | Out-File -FilePath $log -Append -Encoding utf8
        }
        $ErrorActionPreference = "Stop"
    }
    $deliver.ReleaseMutex()
}
