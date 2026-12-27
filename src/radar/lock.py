"""The one lock that says "a browser is using the profile".

`scripts/run-radar.ps1` has held a named mutex since the hourly and the daily pass
started overlapping: both drive a browser on `state/browser-profile/`, and two
browsers cannot hold one user data directory. A run that arrives while another
is working gives up rather than queues.

Delivery was outside that arrangement, and it cost something measurable. The
7.5-hour send on 2026-09-22 ran `chatgpt.deliver`, which opens Chrome on the
same profile, without taking the mutex - so the hourly task could not see it
and started anyway. Nine hourly runs reported `auth_required` for the
signed-in sources in exactly that window. Not a login problem: the profile
was simply held by the delivery.

The scheduled runs take this from PowerShell and a manual send takes it from
here; it is the same kernel object under the same name, so either side sees
the other.
"""
from __future__ import annotations

import contextlib
import ctypes
from typing import Iterator

NAME = "Global\\jev-radar"
# A collecting run is minutes, so a send that arrives during one waits it out
# rather than failing. Past this it goes ahead and says so: a lock nobody
# releases must not be able to stop the day's delivery for good.
WAIT_MS = 10 * 60 * 1000
_TIMEOUT = 0x00000102


@contextlib.contextmanager
def profile_busy(wait_ms: int | None = None) -> Iterator[bool]:
    """Hold the radar's browser lock for the duration. Yields whether we got it.

    Only on Windows, which is where this runs; anywhere else it yields True and
    holds nothing, because the arrangement it is coordinating with is a
    PowerShell task that does not exist there either.
    """
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        yield True
        return
    handle = k32.CreateMutexW(None, False, NAME)
    if not handle:
        yield True
        return
    # An abandoned mutex is a previous holder that died; the lock is ours.
    got = k32.WaitForSingleObject(handle, WAIT_MS if wait_ms is None else wait_ms) != _TIMEOUT
    try:
        yield bool(got)
    finally:
        if got:
            k32.ReleaseMutex(handle)
        k32.CloseHandle(handle)


def held_elsewhere() -> bool:
    """Whether another process is driving a browser on the profile right now.

    The lock is taken at four places in `cli`, which means a code path that opens
    the profile without going through one of them gets no warning. Two Chromiums
    on one `user_data_dir` do not fail loudly: the second one returns a context
    whose pages are a three-node blank document with an empty title, and every URL
    answers 200. On 2026-09-27 that was read as a site refusing the radar, and the
    diagnosis - a dead session, or the site blocking an automated browser - was
    wrong in a way that took an hour and would have led to changing the fetcher.
    The docstring above records the same class of mistake on 2026-09-22 from the
    other side, where a send that skipped the lock made nine collecting runs
    report `auth_required`.

    A mutex is owned per thread, so a caller that already holds it acquires again
    at once and reads False; only a hold in another process times out. That is
    exactly the distinction worth reporting, so this is safe to call from inside
    code that is already under `profile_busy`.
    """
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False
    handle = k32.CreateMutexW(None, False, NAME)
    if not handle:
        return False
    try:
        if k32.WaitForSingleObject(handle, 0) == _TIMEOUT:
            return True
        k32.ReleaseMutex(handle)
        return False
    finally:
        k32.CloseHandle(handle)
