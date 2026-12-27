"""Hand the day's digests to ChatGPT or Gemini, one conversation per company.

This drives the owner's own signed-in ChatGPT in the radar's browser profile:
it opens a new conversation, types one prompt, sends it, and moves on. It does
nothing else there - it does not read replies back, touch settings, or open
anything already in the sidebar. The reply is for the owner to find on their
screen, which is the whole point of sending it there rather than answering it
here.

Automating chatgpt.com is at the owner's risk: OpenAI's terms speak against
automated access, and the account is theirs. `radar digest` without --send
writes the same prompts to files and touches nothing.

Gemini (2026-11-17, owner) is driven the same way and carries the same risk
under Google's terms. Only what differs between the two sites lives in `Site`;
the pacing, the retries and the records are one code path. Which one is used
is `state/deliver_to.txt`, set by `radar deliver-to`.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from . import store, ui_pick
from .paths import OUT, PROFILE, STATE
from .sources.browser import _context, _drop_stale_clearance

HOME = "https://chatgpt.com/"
# Where to find a Chrome with its debugging port open.
#
# Playwright's own Chromium cannot deliver here whatever it is pointed at:
# chatgpt.com answered 52 of 52 `/backend-api/` calls with
# `cf-mitigated: challenge`, so history, projects and sending died together. The
# same profile, the same cookies, driven by the installed Chrome instead,
# answered 200 fifty-four times. Nothing is pretended for that to work - it is
# that browser, so it is scored as that browser.
CDP_DEFAULT = "http://127.0.0.1:9222"
# Chrome 136 refuses --remote-debugging-port on the default user data directory,
# which is the point of that change: it stops programs from driving the browser
# someone is signed into. A directory of our own is not that, and the radar
# already keeps one - the collectors' profile, which is a Chromium user data
# directory like any other and is already signed in.
CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
)
CHROME_WAIT_S = 25
# How long Chrome gets to shut itself down, and so to write the profile, before
# it is forced. Ten seconds is past what a healthy close takes.
CHROME_CLOSE_S = 10
# No selector for the composer or the send button: which control does what is
# asked of Jev, the same way the collectors ask which element is a post. The
# first delivery this module ever made typed into a page whose composer had
# moved, reported success, and posted nothing.
COMPOSER_INTENT = "長いプロンプトを打ち込む入力欄"
COMPOSER_Q = ("この画面で、長文のメッセージを入力する欄はどれか。"
              "検索欄や短い名前の入力欄ではない。")
SEND_INTENT = "入力した文章を送信するボタン"
SEND_Q = ("入力済みの文章を送信するボタンはどれか。"
          "音声入力・添付・設定・新規作成のボタンではない。")
STOP = 'button[data-testid="stop-button"]'
# The turn markers moved. On 2026-09-28 a live conversation had no
# `data-message-author-role` anywhere; each turn was marked by
# `data-chatgpt-search-unit-key` ending in `:assistant` / `:user`. Every send
# from 9/26 on was recorded `no_reply` (88 of 88), because `_confirm` never saw
# a reply, and `_fresh` saw every thread as empty, which turned the new-chat
# check below into a check of nothing. Both markers are accepted, old first.
ASSISTANT = ('[data-message-author-role="assistant"], '
             '[data-chatgpt-search-unit-key$=":assistant"]')
# A conversation id the client made up, before the server had the message. Two
# shapes have been seen - `WEB:` and `local-chatgpt:` - and what they share is a
# colon inside the id, which a server id never carries (`/c/6ab7a1f9-92e0-...`).
# So the test is the colon, not the word: the code matched `/c/WEB:` literally,
# ChatGPT changed the prefix to `local-chatgpt:`, and the guard went quietly
# stale. Every send then reported `no_reply`, which means "taken but no answer
# yet", and 33 items were written to `deliveries` for three conversations that
# never left the browser. The exact failure the guard was written to stop.
LOCAL_ID = re.compile(r"/c/[^/?#]*(?::|%3A)", re.I)
USER_MSG = ('[data-message-author-role="user"], '
            '[data-chatgpt-search-unit-key$=":user"]')


@dataclass(frozen=True)
class Site:
    """What one delivery target does differently. Everything else is shared."""
    name: str
    home: str
    assistant: str
    user_msg: str
    # True while the tab's URL is not yet a conversation the server issued.
    local: Callable[[str], bool]
    # Run on an empty conversation before anything is typed, or None.
    prepare: Callable[[Any], None] | None = None


# Gemini keeps a new chat at /app until the server has the message, then moves
# it to /app/<hex id>. So a URL without that id is the local state, the same
# role ChatGPT's client-side id plays. The turn elements are Gemini's own
# custom tags. Both held on the first live send, 2026-11-17.
GEMINI_ID = re.compile(r"/app/[0-9a-f]{8,}", re.I)
TARGET_FILE = STATE / "deliver_to.txt"

# The owner's choice for Gemini (2026-11-17): the Hydrogen model at the High
# thinking level. On that day the account defaulted to Hydrogen at Low. The
# words are the menu's own; which control opens the menu is asked of Jev like
# every other control here.
GEMINI_MODE = "Hydrogen"
GEMINI_THINKING = "High"
MODE_INTENT = "モデルを選ぶメニューを開くボタン"
MODE_Q = ("この画面で、使うモデル（モード）を切り替えるメニューを開くボタンはどれか。"
          "送信・新規チャット・設定・アカウントのボタンではない。")


def _pick_radio(page: Any, word: str) -> bool:
    """In the open menu, select the radio item whose text carries `word`."""
    for el in page.query_selector_all('[role="menuitemradio"]'):
        if el.is_visible() and word.casefold() in (el.inner_text() or "").casefold():
            if el.get_attribute("aria-checked") != "true":
                el.click()
                page.wait_for_timeout(800)
            return True
    return False


def _gemini_mode(page: Any) -> None:
    """Hydrogen, High. Said in the log and left as it is if the menu has moved.

    Not a reason to hold the delivery back: a digest answered by another model
    still reaches the owner, and one that is never sent does not.
    """
    def menu() -> Any:
        btn = ui_pick.choose(page, MODE_INTENT, MODE_Q, "gemini:mode")
        if btn is None:
            return None
        btn.click()
        page.wait_for_timeout(1200)
        return btn

    try:
        if menu() is None:
            print("  gemini: モデルのメニューが見つからない。既定のまま送る")
            return
        if not _pick_radio(page, GEMINI_MODE):
            print(f"  gemini: {GEMINI_MODE} がメニューにない。既定のまま送る")
            page.keyboard.press("Escape")
            return
        # Choosing a model closes the menu; the thinking level is a submenu,
        # the one item there that is not itself a choice.
        if not any(el.is_visible() for el in page.query_selector_all('[role="menuitemradio"]')):
            menu()
        sub = [el for el in page.query_selector_all('[role="menuitem"]') if el.is_visible()]
        if len(sub) == 1:
            sub[0].click()
            page.wait_for_timeout(1200)
            if not _pick_radio(page, GEMINI_THINKING):
                print(f"  gemini: 思考レベル {GEMINI_THINKING} がない。既定のまま送る")
        else:
            print("  gemini: 思考レベルの項目が見つからない。既定のまま送る")
        for _ in range(2):
            page.keyboard.press("Escape")
        page.wait_for_timeout(500)
    except Exception as exc:
        print(f"  gemini: モデルを選べなかった（{str(exc)[:80]}）。既定のまま送る")


SITES = {
    "chatgpt": Site("chatgpt", HOME, ASSISTANT, USER_MSG,
                    lambda url: bool(LOCAL_ID.search(url))),
    "gemini": Site("gemini", "https://gemini.google.com/app",
                   "model-response message-content", "user-query",
                   lambda url: not GEMINI_ID.search(url), _gemini_mode),
}

def target() -> str:
    """The delivery target the owner chose; ChatGPT when nothing is set."""
    try:
        name = TARGET_FILE.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "chatgpt"
    return name if name in SITES else "chatgpt"


def set_target(name: str) -> None:
    if name not in SITES:
        raise ValueError(f"送信先は {', '.join(SITES)} のどれか")
    TARGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    TARGET_FILE.write_text(name + "\n", encoding="utf-8")
# Which control starts a new conversation is asked, like every other control
# here. Reloading the app instead was the old way and it is what this replaces.
NEW_CHAT_INTENT = "新しい会話を始める操作"
NEW_CHAT_Q = ("この画面で、新しい空の会話を始める操作はどれか。"
              "既にある会話を開くリンク、検索、共有、設定、"
              "モデルやプランの選択ではない。")
# The app is already running when this is pressed, so the wait is a fraction of
# a cold boot's.
NEW_CHAT_SETTLE_MS = 2_500
REPLY_TIMEOUT = 90_000
SETTLE_MS = 9_000
# One conversation is one visit, not a burst. 20s was measured against a batch
# of 16; at 54 it ran into the account's own rate limit partway through. The
# point of the gap is not to recover from a limit but to stay clear of one, so
# it is minutes now, and drawn rather than fixed: a message every 60.0 seconds
# is a pattern no person produces, and a pace that is regular is as much a
# signal as a pace that is fast. Drawn uniformly, 54 conversations take about
# three hours, which an unattended daily run has and a person watching does
# not - `--per-conversation` is the lever for that.
BETWEEN_S = (60, 300)
MAX_BETWEEN_S = 900     # ceiling for the widening after a refusal
# Consecutive accepted conversations after which a widened gap is halved back
# toward BETWEEN_S. The widening used to last for the rest of the batch: on
# 2026-09-30 one stop at the first conversation, during an OpenAI incident that
# ended at 08:14, kept the gap at 120-600 s until 16:50 - 73 conversations at a
# median seven minutes apart, and nine hourly collections skipped behind it.
RECOVER_AFTER = 3
# What to wait when the account says it is being asked too often and gives no
# Retry-After. Its own notice says a few minutes; ten is a few with room.
RATE_LIMIT_WAIT_S = 600
RETRY_WAIT_S = 900      # the check clears with time, not with cleverness
RETRIES = 4


# Cloudflare answers some visits with a check instead of the site. Nothing here
# tries to get past it: it is detected so the run says so and stops, rather than
# typing into whatever happens to be on the page.
CHALLENGE_TITLES = ("just a moment", "しばらくお待ちください", "attention required",
                    "checking your browser")


class NotSignedIn(RuntimeError):
    pass


class Challenged(RuntimeError):
    """The site is asking the browser to prove itself. Not ours to answer."""


class Delivery(RuntimeError):
    """Typed and sent, but nothing came back. Treated as not delivered."""


class AlreadySent(RuntimeError):
    """This exact material went to this company before. Refuse, do not type it.

    The item-level filter in `digest.build` is what normally keeps a second pass
    from repeating the first, and it is not enough on its own: it reads
    `deliveries`, which is written after a send is confirmed, so a send that was
    taken but never confirmed left no trace and came round again. This is the
    stop that does not depend on the confirmation working - the fingerprint is
    written before the composer is touched, so a repeat is refused even if
    everything after the send went wrong last time.
    """


class RateLimited(RuntimeError):
    """The account's own limit, not a bot check.

    Raised on either of two signals, never on the sentence itself: a 429, or a
    dialog standing over the page (`_blocked`). Both are structure, which does
    not move when the wording or the language does. `wait_s` is the server's
    own Retry-After when it sent one.

    `kind` says which of the two it was. Until 2026-09-30 both were printed as
    "429", so the stop on that morning - inside OpenAI's own incident of 02:52
    to 08:14 JST - could not be told apart from a dialog after the fact.
    `where` is the refused path, or the dialog's own text and a screenshot.
    """

    def __init__(self, message: str, wait_s: int, kind: str = "429", where: str = ""):
        super().__init__(message)
        self.wait_s = wait_s
        self.kind = kind
        self.where = where
        self.done: list[dict] = []


class _Limit:
    """Records the last 429 seen on this page, from the response itself.

    It keeps the URL too, and that turned out to be the missing measurement.
    Told only "429", the run could say the account was being asked too often -
    and the owner answered that their own typing went through at the same time,
    which rules that out: a quota that stops one and not the other is not a
    quota. Which request was refused is the whole question, and nothing here
    was recording it. It is now, in the error the run reports.
    """

    def __init__(self, page: Any):
        self.hit: int | None = None
        self.where: str = ""
        page.on("response", self._saw)

    def _saw(self, resp: Any) -> None:
        if resp.status != 429:
            return
        after = 0
        try:
            after = int(float(resp.headers.get("retry-after") or 0))
        except (TypeError, ValueError):
            after = 0
        self.hit = after or RATE_LIMIT_WAIT_S
        # Path only. A chatgpt.com query string can carry identifiers, and this
        # goes into a log the owner reads and into `runs.detail`.
        try:
            self.where = urllib.parse.urlsplit(resp.url).path[:120]
        except Exception:
            self.where = ""

    def take(self) -> int | None:
        hit, self.hit = self.hit, None
        return hit

    def took(self) -> str:
        where, self.where = self.where, ""
        return where


def _challenged(page: Any) -> bool:
    title = (page.title() or "").strip().casefold()
    return any(t in title for t in CHALLENGE_TITLES)


def _blocked(page: Any) -> bool:
    """Is a modal standing between us and the composer?

    The account's rate limit does not arrive as a 429 - the conversation list
    answers 200 with nothing in it - it arrives as a modal saying access to
    conversations is restricted for a while. So the check is the modal itself,
    which is structure rather than a sentence: the wording is localized and the
    status code is not there to read.

    Anything else modal stops the run too, and that is the safe way round. A
    dialog nobody answered is not a screen to type a prompt into.

    `aria-modal` is not part of the test: the notice measured on 2026-09-22
    carried `role="dialog"` and no `aria-modal` at all, so requiring it saw
    nothing while the dialog was plainly on screen.
    """
    return any(el.is_visible() for el in page.query_selector_all('[role="dialog"]'))


def _composer(page: Any, site: Site) -> Any:
    return ui_pick.choose(page, COMPOSER_INTENT, COMPOSER_Q, f"{site.name}:composer")


def _compose(page: Any, prompt: str, site: Site) -> None:
    box = _composer(page, site)
    if box is None:
        raise NotSignedIn(
            f"{site.name}: 入力欄が見つからない。サインインしていないか、"
            f"画面がまるごと変わっている。  radar login {site.name}  を実行のこと。")
    box.click()
    # The composer keeps a draft across visits, so a prompt typed into it lands
    # after whatever was left there last time - one run appended today's digest
    # to yesterday's unsent one. Clear it first.
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    # insert_text puts the whole prompt in at once and fires the input events
    # the editor listens for. Typing it key by key would take minutes and would
    # send the message on the first newline.
    page.keyboard.insert_text(prompt)
    page.wait_for_timeout(600)


def _send(page: Any, site: Site) -> None:
    btn = ui_pick.choose(page, SEND_INTENT, SEND_Q, f"{site.name}:send")
    if btn and btn.is_enabled():
        btn.click()
    else:
        page.keyboard.press("Enter")


def _fresh(page: Any, site: Site) -> bool:
    """An empty thread, with nothing said in it yet."""
    return (page.query_selector(site.assistant) is None
            and page.query_selector(site.user_msg) is None)


def _new_chat(page: Any, site: Site) -> bool:
    """Start an empty conversation in the tab already open. True if it worked.

    The check afterwards is not politeness, it is the whole safety of this path.
    `_confirm` reads the first assistant bubble, so if the click did nothing the
    previous conversation's reply is still standing there - non-empty, under a
    server-issued id - and the next prompt would be typed into that thread and
    reported as delivered. So the thread has to be visibly empty before anything
    is typed, and when it is not, the caller falls back to loading the app.
    """
    btn = ui_pick.choose(page, NEW_CHAT_INTENT, NEW_CHAT_Q, f"{site.name}:new_chat")
    if btn is None:
        return False
    try:
        btn.click()
    except Exception:
        return False
    page.wait_for_timeout(NEW_CHAT_SETTLE_MS)
    return _fresh(page, site)


def _fingerprint(d: dict) -> str:
    """What is in this conversation, by item, not by wording.

    Every member of every cluster, the same ids `mark_delivered` is given. A
    sibling left out would make the fingerprint move when the cluster is redrawn,
    and a fingerprint that moves is not a guard.
    """
    ids = [i for s in d.get("stories", []) for i in s.get("member_ids", [])]
    return store.digest_fingerprint(d["org"], ids or [d.get("slug", d["org"])])


def _confirm(page: Any, site: Site) -> str:
    """Wait until the server has actually taken the message.

    Two things are checked, because each on its own has already reported a
    delivery that never happened.

    The URL is not evidence by itself. Pressing send routes the tab to
    /c/WEB:<uuid> immediately - an id the client makes up locally, before the
    server has accepted anything - so a refused post looks exactly like one that
    worked. A conversation the server accepted loses that WEB: prefix.

    An assistant bubble is not evidence by itself either. It is inserted the
    moment send is pressed and sits there empty, and when the request fails it
    fills with an error, which is text like any other. So a reply that is
    non-empty AND an id that has stopped being a local one is a delivery.

    Losing the local prefix is the part that says the server took the message, and
    that is also the answer when the reply never arrives. Those two outcomes used
    to be one error, and treating them alike cost the owner three identical xAI
    conversations: the run reported `sent=0`, nothing was written to
    `deliveries`, and the next pass built the same prompt and sent it again. The
    message had been in their ChatGPT every time.

    So a real id with no reply returns "no_reply" instead of raising. The reply
    is what the owner reads, on their own screen, whenever they open it - the
    radar's job ended when the message was taken. Only a URL still carrying the
    local prefix is a failure, and that one is safe to retry because the
    server never had it.
    """
    deadline = time.monotonic() + REPLY_TIMEOUT / 1000
    while time.monotonic() < deadline:
        node = page.query_selector(site.assistant)
        text = (node.inner_text() or "").strip() if node else ""
        if text and not site.local(page.url):
            return "ok"
        page.wait_for_timeout(1500)
    if site.local(page.url):
        raise Delivery(
            f"送信したが会話が作られていない（{page.url}）。"
            f"URL がクライアント側の仮 id のままで、サーバは受け取っていない。"
            f"下書きは out/digest/ に残っている。")
    return "no_reply"


def deliver(digests: Iterable[dict],
            on_event: Callable[[str, dict], None] | None = None,
            headless: bool = True, between_s: tuple[int, int] = BETWEEN_S,
            retries: int = RETRIES, retry_wait_s: int = RETRY_WAIT_S,
            cdp: str | None = None, resend: bool = False,
            to: str = "chatgpt") -> list[dict]:
    """Keep at it until every company is delivered, or the attempts run out.

    The delivery is the radar's job to finish, not the owner's to pick up: a run
    that stopped halfway leaves prompts on disk that nobody asked to be handed a
    text file. So a refused visit is waited out and retried, and only the
    companies still undelivered are retried - nobody is sent twice.

    What this does not do is get past the check. The wait is the whole method:
    Cloudflare lets the browser through again after a while, and if it does not,
    this reports that it could not deliver rather than dressing the browser up
    as something else.
    """
    def _slug(d: dict) -> str:
        return d.get("slug", d["org"])

    pending = list(digests)
    done: list[dict] = []
    calm_s = between_s
    for attempt in range(1, retries + 1):
        if not pending:
            break
        try:
            rows = send(pending, on_event=on_event, headless=headless,
                        between_s=between_s, cdp=cdp, resend=resend, calm_s=calm_s,
                        to=to)
        except RateLimited as exc:
            # The account's own limit. Waiting is the answer, and the gap is
            # widened for what is left: going back in at the same pace is what
            # produced the 429 in the first place.
            done.extend(exc.done)
            sent = {r["slug"] for r in exc.done if r["ok"]}
            pending = [d for d in pending if _slug(d) not in sent]
            between_s = (min(between_s[0] * 2, MAX_BETWEEN_S),
                         min(between_s[1] * 2, MAX_BETWEEN_S))
            why = "429" if exc.kind == "429" else "画面を塞ぐダイアログ"
            # Kept in `runs` too: the log is rotated by nobody, but it is read
            # by nobody either, and the next stop should be traceable.
            try:
                store.record_run(to, "rate_limited",
                                 detail=f"{exc.kind}: {exc.where}"[:500])
            except Exception:
                pass
            if on_event:
                on_event("waiting", {"label": f"{len(pending)} 本", "n": len(pending),
                                     "ok": False, "seconds": exc.wait_s,
                                     "error": f"{why}（{exc.where}）。{exc.wait_s}秒待って再開"
                                              f"（以後の間隔 {between_s[0]}-"
                                              f"{between_s[1]}秒、{RECOVER_AFTER}本通れば戻す）"})
            time.sleep(exc.wait_s)
            continue
        except (Challenged, NotSignedIn, NoBrowser) as exc:
            if isinstance(exc, (NotSignedIn, NoBrowser)) or attempt == retries:
                for d in pending:
                    done.append({"org": d["org"], "slug": _slug(d),
                                 "label": d["label"], "n": d["n"],
                                 "ok": False, "error": str(exc)[:200], "seconds": 0.0})
                    if on_event:
                        on_event("failed", done[-1])
                break
            if on_event:
                on_event("waiting", {"label": f"{len(pending)} 社", "n": len(pending),
                                     "ok": False, "seconds": retry_wait_s,
                                     "error": f"確認画面。{retry_wait_s}秒待って再試行"
                                              f"（{attempt}/{retries - 1}）"})
            time.sleep(retry_wait_s)
            continue
        done.extend(rows)
        # By conversation, not by company: a company with more stories than fit
        # in one takes several, and keying on the company would drop the parts
        # that had not been sent yet the moment the first one went.
        sent = {r["slug"] for r in rows if r["ok"]}
        pending = [d for d in pending if _slug(d) not in sent]
        if pending and attempt < retries:
            time.sleep(retry_wait_s)
    return done


class NoBrowser(RuntimeError):
    """No Chrome is listening on the debugging port."""


def _port_open(cdp: str) -> bool:
    try:
        with urllib.request.urlopen(cdp.rstrip("/") + "/json/version", timeout=2):
            return True
    except Exception:
        return False


def _chrome() -> str | None:
    return next((p for p in CHROME_PATHS if os.path.exists(p)), None)


def _start_chrome(cdp: str, home: str = HOME) -> subprocess.Popen | None:
    """Open the radar's profile in the installed Chrome, with the port on.

    Started here rather than left to the operator because the delivery has to
    run after the collecting, on the same profile, and two browsers cannot hold
    one user data directory at once. Serial is the only arrangement that works,
    so the step that needs the browser opens it and closes it again.
    """
    exe = _chrome()
    if not exe:
        return None
    port = cdp.rsplit(":", 1)[-1].strip("/")
    proc = subprocess.Popen(
        [exe, f"--remote-debugging-port={port}", f"--user-data-dir={PROFILE}",
         "--no-first-run", "--no-default-browser-check", home],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(CHROME_WAIT_S):
        if _port_open(cdp):
            return proc
        time.sleep(1)
    _stop_chrome(proc)
    return None


def _stop_chrome(proc: subprocess.Popen | None) -> None:
    """Close only the Chrome this module started, children included.

    Asked to close before it is made to. This used to go straight to
    `taskkill /F`, which is a hard kill: Chrome writes its profile - cookies
    included - on the way out, and a session signed in during the send could
    be thrown away by the send's own cleanup. The profile is the whole point of
    starting this browser, so it gets a chance to save. Force is the fallback,
    not the method.
    """
    if proc is None:
        return
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
        try:
            proc.wait(timeout=CHROME_CLOSE_S)
            return
        except subprocess.TimeoutExpired:
            pass
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
    except Exception:
        proc.terminate()


def _attach(pw: Any, cdp: str) -> tuple[Any, Any]:
    """Attach to a Chrome the owner is already running. Returns (context, page).

    The page is a new tab of theirs, and only that tab is closed afterwards -
    never the context and never the browser, which would take their whole Chrome
    down with it.
    """
    try:
        browser = pw.chromium.connect_over_cdp(cdp, timeout=ATTACH_TIMEOUT_MS)
    except Exception as exc:
        raise NoBrowser(
            f"chatgpt: {cdp} に Chrome がいない（{str(exc)[:80]}）。"
            "自動で立ち上げられなかったので、手で開くこと:  "
            r'& "C:\Program Files\Google\Chrome\Application\chrome.exe" '
            f"--remote-debugging-port=9222 --user-data-dir={PROFILE}") from None
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    return ctx, ctx.new_page()


# Every morning delivery from 10/26 to 10/29 failed the same way: the port
# answered, the handshake timed out at 10 s, and the run gave up on the first
# try and left the Chrome it had started running. The same steps by hand at
# 13:47 on 10/29 connected in 0.2 s; what held the morning browser up was not
# found. So the attach waits longer, and a browser that will not complete it is
# closed - when it is one on the radar's own profile, which the owner does not
# use - and started afresh, up to ATTACH_TRIES times (2026-10-29).
ATTACH_TIMEOUT_MS = 30_000
ATTACH_TRIES = 3


def _ours_on_port() -> list[int]:
    """Top-level Chrome processes running the radar's profile with a debug port."""
    prof = str(PROFILE).replace("'", "''")
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object {"
          " $_.CommandLine -like '*--remote-debugging-port*' -and"
          f" $_.CommandLine -like '*{prof}*' -and $_.CommandLine -notlike '*--type=*' }}"
          " | ForEach-Object { $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return []
    return [int(x) for x in out.split() if x.isdigit()]


def _attach_retrying(pw: Any, cdp: str,
                     started: subprocess.Popen | None) -> tuple[Any, Any, Any]:
    """`_attach`, tried again on a fresh browser. Returns (context, page, started)."""
    for attempt in range(1, ATTACH_TRIES + 1):
        try:
            return (*_attach(pw, cdp), started)
        except NoBrowser:
            _stop_chrome(started)
            started = None
            for pid in _ours_on_port():
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               check=False)
            if attempt == ATTACH_TRIES:
                raise
            print(f"  chatgpt: Chrome に接続できない（{attempt}/{ATTACH_TRIES}）。"
                  "開き直して再試行")
            # Long enough for a browser that was still closing to be gone.
            time.sleep(30)
            if not _port_open(cdp):
                started = _start_chrome(cdp)
    raise AssertionError("unreachable")


def _blocked_evidence(page: Any) -> str:
    """What the dialog said, and where its screenshot went."""
    text = ""
    try:
        for el in page.query_selector_all('[role="dialog"]'):
            if el.is_visible():
                text = " ".join((el.inner_text() or "").split())[:200]
                break
    except Exception:
        pass
    shot = ""
    try:
        d = OUT / "digest-blocked"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{time.strftime('%Y%m%d-%H%M%S')}.png"
        page.screenshot(path=str(path))
        shot = str(path)
    except Exception:
        pass
    return f"「{text}」 {shot}".strip()


def send(digests: Iterable[dict], on_event: Callable[[str, dict], None] | None = None,
         headless: bool = True, between_s: tuple[int, int] = BETWEEN_S,
         cdp: str | None = None, resend: bool = False,
         calm_s: tuple[int, int] = BETWEEN_S, to: str = "chatgpt") -> list[dict]:
    """Post one prompt per digest. Returns what happened, per company.

    `between_s` may arrive widened after a refusal; every RECOVER_AFTER
    accepted conversations it is halved again, down to `calm_s`.
    """
    from playwright.sync_api import sync_playwright

    site = SITES[to]
    digests = list(digests)
    out: list[dict] = []
    started_chrome = None
    if cdp and not _port_open(cdp):
        started_chrome = _start_chrome(cdp, site.home)
    with sync_playwright() as pw:
        if cdp:
            ctx, page, started_chrome = _attach_retrying(pw, cdp, started_chrome)
            # A Chrome that was already open is the owner's, and only the tab
            # opened here is closed. One started here is this run's, and it goes
            # when the run does - otherwise the next collection finds the
            # profile held by a browser nobody is looking at.
            def close() -> None:
                page.close()
                _stop_chrome(started_chrome)
        else:
            ctx = _context(pw, headless=headless)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            close = ctx.close
        try:
            page.set_default_timeout(45_000)
            limit = _Limit(page)
            streak = 0
            for i, d in enumerate(digests):
                if i:
                    time.sleep(random.uniform(*between_s))
                started = time.perf_counter()
                fp = _fingerprint(d)
                try:
                    # Asked before anything is typed, and answered from a record
                    # written before the last attempt typed anything either. So
                    # a conversation whose delivery could not be confirmed is
                    # still refused here rather than sent a second time.
                    seen = None if resend else store.sent_digest(fp)
                    if seen:
                        raise AlreadySent(
                            f"同じ内容を {seen['attempted_at'][:16]} に"
                            f"{seen['org']} へ送っている（{seen['state']}）。"
                            f"送らない。{seen['url'] or 'URL未記録'}")
                    store.open_digest(fp, d["org"], d.get("slug", d["org"]), d["n"],
                                      d.get("prompt"))
                    # One visit, not one per conversation. `goto(HOME)` boots the
                    # whole app - account, models, conversation list, and the
                    # token the send is gated behind - and doing that 52 times in
                    # a morning is nothing a person does. The 429s came while the
                    # owner's own typing in their own tab went through, so it was
                    # not the account being throttled; it was this. A person opens
                    # the app once and presses new chat, so that is what this does.
                    if i and _new_chat(page, site):
                        pass
                    else:
                        page.goto(site.home, wait_until="domcontentloaded",
                                  timeout=45_000)
                        page.wait_for_timeout(SETTLE_MS)
                    # Same housekeeping the collectors do: an expired clearance
                    # of ours is worse than none, and it is ours to throw away.
                    # Only ours, though - on an attached Chrome the cookies are
                    # the owner's, and deleting one of theirs to get a page to
                    # load is not this program's business.
                    if not cdp and _challenged(page):
                        _drop_stale_clearance(ctx, page, site.home)
                    if _challenged(page):
                        raise Challenged(
                            f"{site.name}: 確認画面が出ている。これは解かない。"
                            + ("" if cdp else
                               "  --cdp で自分の Chrome に繋いで送る方法がある。")
                            + "  --send を使わず out/digest/ の下書きを貼ってもいい。")
                    if _blocked(page):
                        seen_ = _blocked_evidence(page)
                        # Nothing has been typed yet, so the record opened above
                        # has to go, as it does on the 429 path. Left behind, it
                        # made the retry refuse this conversation as already
                        # sent: on 2026-09-30 学習手法（1/7）, ten items, was lost
                        # that way - and the leftover record is also what shows
                        # that morning's stop was a dialog, not a 429.
                        store.drop_digest(fp)
                        raise RateLimited(
                            f"{site.name}: 画面が塞がれている（利用制限の告知など）{seen_}。"
                            f"{len(digests) - i} 本を残して中断し、"
                            f"{RATE_LIMIT_WAIT_S}秒待つ。",
                            RATE_LIMIT_WAIT_S, kind="dialog", where=seen_)
                    if site.prepare:
                        site.prepare(page)
                    limit.take()   # forget a 429 that belonged to an earlier visit
                    _compose(page, d["prompt"], site)
                    _send(page, site)
                    try:
                        state = _confirm(page, site)
                    except Delivery:
                        # The server never took it, so the record of the attempt
                        # has to go: this material is still owed to the owner.
                        store.drop_digest(fp)
                        wait_s = limit.take()
                        if wait_s is None:
                            raise
                        where = limit.took() or "URL不明"
                        raise RateLimited(
                            f"{site.name}: 429 ({where})。"
                            f"{len(digests) - i} 本を残して中断し、"
                            f"{wait_s}秒待つ。送信済みのものは送り直さない。",
                            wait_s, kind="429", where=where) from None
                    store.close_digest(fp, state, page.url)
                    row = {"org": d["org"], "slug": d.get("slug", d["org"]),
                           "label": d["label"], "n": d["n"],
                           "ok": True, "url": page.url, "reply": state,
                           "seconds": round(time.perf_counter() - started, 1)}
                except (NotSignedIn, Challenged):
                    raise
                except RateLimited as exc:
                    # What this visit already delivered travels with the error,
                    # so the wait resumes the batch instead of starting it over.
                    exc.done = out
                    raise
                except Exception as exc:
                    row = {"org": d["org"], "slug": d.get("slug", d["org"]),
                           "label": d["label"], "n": d["n"],
                           "ok": False, "error": str(exc)[:200],
                           "seconds": round(time.perf_counter() - started, 1)}
                out.append(row)
                if on_event:
                    on_event("sent" if row["ok"] else "failed", row)
                streak = streak + 1 if row["ok"] else 0
                if streak >= RECOVER_AFTER and between_s != calm_s:
                    between_s = (max(calm_s[0], between_s[0] // 2),
                                 max(calm_s[1], between_s[1] // 2))
                    streak = 0
                    if on_event:
                        on_event("waiting", {"label": "間隔", "n": 0, "ok": True, "seconds": 0,
                                             "error": f"{RECOVER_AFTER}本続けて通ったので間隔を"
                                                      f"{between_s[0]}-{between_s[1]}秒に戻す"})
        finally:
            close()
    return out
