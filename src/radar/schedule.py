from __future__ import annotations

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
PERIOD = timedelta(hours=12)
FIRST_DUE = datetime(2026, 1, 1, 11, 10, tzinfo=JST)
LATE_AFTER = timedelta(minutes=40)
BACKSTOP_AFTER = timedelta(minutes=30)
BACKSTOP_ENDS_BEFORE = timedelta(minutes=45)
MAX_ATTEMPTS = 2
LISTED = timedelta(days=7)

ENVIRONMENTS = {f"radar-wait-{m}m": m for m in (1, 5, 15, 60, 240)}

WAITS = (15, 30, 60, 120, 240, 480)
SHORT_WAITS = (15, 30, 60)
CLOCK_SLACK_S = 5

RADAR = "radar.yml"
TIMER = "radar-timer.yml"
HOURLY_CRON = "53 * * * *"
FULL_STEP = "full run"
PUBLISH_STEP = "pages deploy"


def last_due(now: datetime) -> datetime:
    return (FIRST_DUE + (now - FIRST_DUE) // PERIOD * PERIOD).astimezone(JST)


def next_due(now: datetime) -> datetime:
    return last_due(now) + PERIOD


def stamp(when: datetime) -> str:
    return when.astimezone(JST).isoformat(timespec="minutes")


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


class Failure(Exception):
    pass


class ApiError(Failure):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class Passing(ApiError):
    def __init__(self, message: str, status: int = 0, retry_after: float = 0):
        super().__init__(message, status)
        self.retry_after = retry_after


def _transport(method: str, url: str, headers: dict, body: bytes | None):
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


class GitHub:
    def __init__(self, repo: str, token: str, *, ref: str = "main", run_id: int = 0,
                 attempt: int = 1, api: str = "https://api.github.com", transport=_transport,
                 sleep=time.sleep, clock=lambda: datetime.now(timezone.utc)):
        self.base = f"{api}/repos/{repo}"
        self.token, self.ref, self.run_id = token, ref, run_id
        self.booker = f"{run_id}.{attempt}"
        self.transport, self.sleep, self.clock = transport, sleep, clock

    @classmethod
    def from_environment(cls) -> "GitHub":
        env = os.environ
        return cls(env["GITHUB_REPOSITORY"], env["GH_TOKEN"],
                   ref=env.get("GITHUB_REF_NAME", "main"),
                   run_id=int(env.get("GITHUB_RUN_ID", "0")),
                   attempt=int(env.get("GITHUB_RUN_ATTEMPT", "1")),
                   api=env.get("GITHUB_API_URL", "https://api.github.com"))

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.token}",
                   "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "radar-schedule"}
        body = json.dumps(payload).encode() if payload is not None else None
        try:
            status, got, data = self.transport(method, self.base + path, headers, body)
        except (OSError, http.client.HTTPException) as error:
            raise Passing(f"{method} {path}: {error!r}") from error
        if 200 <= status < 300:
            return json.loads(data) if data else {}
        got = {k.lower(): v for k, v in got.items()}
        text = data.decode("utf-8", "replace")[:300] if data else ""
        message = f"{method} {path}: HTTP {status} {text}"
        limited = status == 403 and ("retry-after" in got
                                     or got.get("x-ratelimit-remaining") == "0"
                                     or "rate limit" in text.lower())
        if status >= 500 or status in (408, 429) or limited:
            after = got.get("retry-after", "")
            raise Passing(message, status, float(after) if after.isdigit() else 0)
        raise ApiError(message, status)

    def retrying(self, attempt, waits=WAITS):
        for wait in (*waits, None):
            try:
                return attempt()
            except Passing as error:
                if wait is None:
                    raise
                wait = max(wait, min(error.retry_after, WAITS[-1]))
                print(f"passing error, again in {wait:.0f}s: {error}", file=sys.stderr)
                self.sleep(wait)

    def get(self, path: str, waits=WAITS) -> dict:
        return self.retrying(lambda: self.call("GET", path), waits)

    def runs(self, workflow: str, since: datetime | None = None, waits=WAITS) -> list[dict]:
        query = "per_page=100"
        if since:
            query += f"&created=%3E%3D{since.astimezone(timezone.utc):%Y-%m-%d}"
        found: list[dict] = []
        for page in range(1, 11):
            batch = self.get(f"/actions/workflows/{workflow}/runs?{query}&page={page}",
                             waits)["workflow_runs"]
            found += batch
            if len(batch) < 100 or not since:
                break
        return found

    def jobs(self, run_id: int, waits=WAITS) -> list[dict]:
        return self.get(f"/actions/runs/{run_id}/jobs?filter=latest&per_page=100", waits)["jobs"]

    def timer_minutes(self, environment: str) -> int:
        try:
            found = self.get(f"/environments/{environment}")
        except ApiError as error:
            if error.status == 404:
                raise Failure(f"environment {environment} does not exist") from error
            raise
        return max((rule.get("wait_timer", 0) for rule in found.get("protection_rules", [])
                    if rule.get("type") == "wait_timer"), default=0)

    def require_timer(self, environment: str) -> None:
        minutes, needed = self.timer_minutes(environment), ENVIRONMENTS[environment]
        if minutes < needed:
            raise Failure(f"environment {environment} has a wait timer of {minutes} minutes, "
                          f"{needed} are counted on")

    def start(self, workflow: str, inputs: dict[str, str], title: str) -> None:
        def attempt():
            if any(run["display_title"] == title and run["id"] != self.run_id
                   for run in self.call("GET", f"/actions/workflows/{workflow}/runs?per_page=100")
                   ["workflow_runs"]):
                print(f"already started: {title}")
                return
            self.call("POST", f"/actions/workflows/{workflow}/dispatches",
                      {"ref": self.ref, "inputs": inputs})
            print(f"started: {title}")
        self.retrying(attempt)


@dataclass(frozen=True)
class FullRun:
    run_id: int
    state: str
    started: datetime | None = None
    published: datetime | None = None
    ended: datetime | None = None


FAILED = ("failure", "cancelled", "timed_out", "startup_failure")


def _when(item: dict | None, key: str) -> datetime | None:
    return parse(item[key]) if item and item.get(key) else None


def full_run(run: dict, jobs: list[dict]) -> FullRun | None:
    parts = run["display_title"].split(" | ")
    event, cadence = (parts + ["", ""])[1:3]
    named = (event == "workflow_dispatch" and cadence == "all"
             or event == "schedule" and cadence not in (HOURLY_CRON, "unknown", ""))
    by_name = {job["name"]: job for job in jobs}
    radar, ready = by_name.get("radar"), by_name.get("ready")
    steps = {step["name"]: step for step in (radar or {}).get("steps") or []}
    if not named and steps.get(FULL_STEP, {}).get("conclusion") != "success":
        return None
    run_id = run["id"]
    publish = steps.get(PUBLISH_STEP)
    published = (_when(publish, "completed_at")
                 if publish and publish.get("conclusion") == "success" else None)
    ran = radar is not None and radar.get("conclusion") != "skipped" and bool(steps)
    if not ran:
        if ready and ready.get("conclusion") in FAILED:
            return FullRun(run_id, "failed",
                           _when(ready, "started_at") or parse(run["created_at"]))
        if run["status"] == "completed" or (radar or {}).get("conclusion") == "skipped":
            return None
        return FullRun(run_id, "waiting")
    started = _when(radar, "started_at") or parse(run["created_at"])
    if radar.get("status") != "completed":
        return FullRun(run_id, "running", started, published)
    state = "done" if radar.get("conclusion") == "success" else "failed"
    return FullRun(run_id, state, started, published, _when(radar, "completed_at"))


def full_runs_for(github: GitHub, due: datetime, waits=WAITS) -> list[FullRun]:
    found = []
    for run in github.runs(RADAR, due - timedelta(days=1), waits):
        if run["id"] == github.run_id:
            continue
        if run["status"] == "completed" and parse(run["updated_at"]) < due:
            continue
        item = full_run(run, github.jobs(run["id"], waits))
        if item and (item.state == "waiting" or due <= item.started < due + PERIOD):
            found.append(item)
    return found


def served(github: GitHub) -> bool:
    due = last_due(github.clock())
    return any(item.state != "waiting" for item in full_runs_for(github, due))


def backstop(github: GitHub) -> bool:
    now = github.clock()
    due = last_due(now)
    if not due + BACKSTOP_AFTER <= now < due + PERIOD - BACKSTOP_ENDS_BEFORE:
        return False
    found = full_runs_for(github, due, SHORT_WAITS)
    if any(item.state != "failed" for item in found):
        return False
    return len(found) < MAX_ATTEMPTS


def advance(github: GitHub, due: datetime) -> None:
    left = (due - github.clock()).total_seconds()
    if left <= -PERIOD.total_seconds():
        print(f"{stamp(due)} is past: the next one has its own booking")
        return
    fitting = [(minutes, name) for name, minutes in ENVIRONMENTS.items() if minutes * 60 <= left]
    if not fitting:
        github.sleep(max(left, 0))
        github.start(RADAR, {"cadence": "all", "due": stamp(due)},
                     f"radar | workflow_dispatch | all | {stamp(due)}")
        return
    environment = max(fitting)[1]
    github.require_timer(environment)
    inputs = {"due": stamp(due), "environment": environment, "by": github.booker}
    github.start(TIMER, inputs,
                 f"radar-timer | {inputs['due']} | {environment} | from {inputs['by']}")


def step(github: GitHub, environment: str, due: datetime) -> None:
    if environment not in ENVIRONMENTS:
        raise Failure(f"{environment} is not an environment of the wait")
    github.require_timer(environment)
    run = github.get(f"/actions/runs/{github.run_id}")
    waited = (github.clock() - parse(run["run_started_at"])).total_seconds()
    if waited < ENVIRONMENTS[environment] * 60 - CLOCK_SLACK_S:
        raise Failure(f"only {waited:.0f}s passed under {environment}: its wait timer did not hold")
    advance(github, due)


def book(github: GitHub) -> None:
    due = next_due(github.clock())
    prefix = f"radar-timer | {stamp(due)} | "
    if any(run["status"] != "completed" and run["display_title"].startswith(prefix)
           for run in github.runs(TIMER)):
        print(f"{stamp(due)} is booked")
        return
    advance(github, due)


def load_record(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        parse(data["since"])
        data["runs"].items()
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def record(github: GitHub, path: Path, full_now: bool) -> None:
    now = github.clock()
    old = load_record(path) or {}
    runs: dict[str, dict] = dict(old.get("runs", {}))
    seen = set(old.get("seen", []))
    mine = str(github.run_id)
    if full_now:
        runs[mine] = {"started": stamp(now), "published": stamp(now), "ended": None}
    try:
        listed = github.runs(RADAR, now - LISTED - timedelta(days=1), SHORT_WAITS)
        for run in listed:
            key = f"{run['id']}.{run.get('run_attempt', 1)}"
            if key in seen:
                continue
            item = full_run(run, github.jobs(run["id"], SHORT_WAITS))
            if run["id"] == github.run_id:
                if full_now and item and item.started:
                    runs[mine]["started"] = stamp(item.started)
                continue
            if item and item.published:
                runs[str(item.run_id)] = {
                    "started": stamp(item.started), "published": stamp(item.published),
                    "ended": stamp(item.ended) if item.ended else None}
            elif run["status"] == "completed":
                runs.pop(str(run["id"]), None)
            if run["status"] == "completed":
                seen.add(key)
        seen &= {f"{run['id']}.{run.get('run_attempt', 1)}" for run in listed}
    except ApiError as error:
        print(f"::warning title=RADAR_RUN_RECORD::{error}")
    last = max(runs, key=lambda key: parse(runs[key]["published"]), default=None)
    runs = {key: value for key, value in runs.items()
            if key == last or parse(value["started"]) >= now - LISTED - PERIOD}
    since = old.get("since")
    if not since:
        due = last_due(now)
        met = any(parse(value["started"]) >= due for value in runs.values())
        since = stamp(due if met else next_due(now))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"since": since, "runs": runs, "seen": sorted(seen)},
                               indent=1) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    command, *rest = argv
    try:
        github = GitHub.from_environment()
        if command == "step":
            step(github, os.environ["WAIT_ENVIRONMENT"], parse(os.environ["DUE"]))
        elif command == "book":
            book(github)
        elif command in ("once", "backstop"):
            answer = (("false" if served(github) else "true") if command == "once"
                      else ("all" if backstop(github) else "fast"))
            print(answer)
        elif command == "record":
            record(github, Path(rest[0]), os.environ.get("CADENCE") == "all")
        else:
            raise Failure(f"unknown command: {command}")
    except Failure as error:
        print(f"::error title=RADAR_SCHEDULE::{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
