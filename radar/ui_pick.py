"""Which element to press, decided by Jev instead of by a selector written here.

Every selector in this repo is a guess about a page that someone else owns, and
the guesses keep losing: YouTube dropped the element ids this radar was reading,
and the first ChatGPT delivery typed into a page whose composer had moved. A
hand-written selector says "press the thing I saw last time"; what is actually
wanted is "press the thing that does X", and deciding what a thing is, is the
one job this pipeline already gives to Jev.

So the page enumerates its own interactive elements, describes each one in the
words the page itself uses (role, label, placeholder, test id, visible text),
and Jev picks. The intent - "the box a long prompt is typed into" - is written
here, because a question has to be asked in words. Which element answers it is
not written here.

The pick is cached per (host, intent) by the chosen element's own description,
so the model is asked once and again only when the page changes underneath it.
"""
from __future__ import annotations

import json
from typing import Any

from typesafe_sdk import Choice, TypeSafeClient, TypeSafeError

from . import events
from .paths import STATE, load_env

CACHE = STATE / "ui_picks.json"
# The cap cuts in document order, so it is a promise that everything worth
# choosing appears early - and on ChatGPT that promise was false. An expanded
# sidebar put more than 35 buttons and links ahead of the composer, so the one
# element the question was about never reached Jev, which answered none and was
# right to. It is cheap to carry more: the candidates are a few words each, and
# Jev charges for input only.
# Raised twice for the same reason: the cap cuts in document order, so anything
# past it never reaches Jev; one measured page filled 150 slots with chrome
# before the control that was wanted. Input is what Jev charges for and a
# candidate is a few words, so the cap is generous on purpose.
MAX_CANDIDATES = 400
MODEL = "jev-latest"
NONE = "none"

# Everything a person could press or type into. Kept structural: no element is
# preferred for what its text says - that is the judgement being delegated.
ENUMERATE = r"""
(max) => {
  const sel = 'button, [role="button"], a[href], textarea, input, ' +
              '[contenteditable="true"], [role="textbox"], [role="combobox"]';
  const out = [];
  document.querySelectorAll('[data-jev-pick]').forEach(e => e.removeAttribute('data-jev-pick'));
  // Walks into open shadow roots. Some pages keep their buttons inside a web
  // component, where a flat querySelectorAll saw 150 elements and none of them
  // was the button. Playwright's own selectors pierce
  // open shadow roots, so the data-jev-pick marker still resolves afterwards.
  const visit = (root) => {
    for (const e of root.querySelectorAll('*')) {
      if (out.length >= max) return;
      if (e.matches && e.matches(sel)) {
        const r = e.getBoundingClientRect();
        const cs = getComputedStyle(e);
        if (r.width >= 4 && r.height >= 4 &&
            cs.visibility !== 'hidden' && cs.display !== 'none' && cs.opacity !== '0' &&
            !e.hasAttribute('data-jev-pick')) {
          const i = out.length;
          e.setAttribute('data-jev-pick', String(i));
          out.push({
            i,
            tag: e.tagName.toLowerCase(),
            type: e.getAttribute('type') || null,
            role: e.getAttribute('role') || null,
            label: e.getAttribute('aria-label') || null,
            placeholder: e.getAttribute('placeholder') || e.getAttribute('data-placeholder') || null,
            testid: e.getAttribute('data-testid') || null,
            id: e.id || null,
            editable: e.getAttribute('contenteditable') === 'true',
            disabled: e.disabled === true || e.getAttribute('aria-disabled') === 'true',
            text: (e.innerText || e.value || '').replace(/\s+/g, ' ').trim().slice(0, 80),
            at: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]
          });
        }
      }
      if (e.shadowRoot) visit(e.shadowRoot);
    }
  };
  visit(document);
  return out;
}
"""


def _describe(c: dict) -> str:
    bits = [f"<{c['tag']}{'/' + c['type'] if c['type'] else ''}>"]
    for key, name in (("role", "role"), ("label", "aria-label"),
                      ("placeholder", "placeholder"), ("testid", "data-testid"),
                      ("id", "id")):
        if c.get(key):
            bits.append(f"{name}={c[key]}")
    if c.get("editable"):
        bits.append("contenteditable")
    if c.get("disabled"):
        bits.append("disabled")
    if c.get("text"):
        bits.append(f'text="{c["text"]}"')
    x, y, w, h = c["at"]
    bits.append(f"位置({x},{y}) 大きさ{w}x{h}")
    return " ".join(bits)


def _signature(c: dict) -> str:
    """What identifies this element across page loads, in the page's own terms."""
    return json.dumps({k: c.get(k) for k in ("tag", "role", "label", "testid",
                                             "id", "placeholder", "editable")},
                      ensure_ascii=False, sort_keys=True)


def _cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _remember(key: str, sig: str) -> None:
    data = _cache()
    data[key] = sig
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


# One Choice over 400 options came back `none` on a page whose button was in
# the list, described exactly - `data-testid=follow-button` reading "フォロー".
# Asked over a slice of the same list it is picked immediately. So the list is
# asked in slices rather than trimmed: trimming decides in code which elements
# were worth showing, which is the judgement being delegated. Jev charges for
# input only and a candidate is a few words, so the extra calls are close to
# free.
CHUNK = 100


def _ask(intent: str, instructions: str, cands: list[dict]) -> int | None:
    for i in range(0, len(cands), CHUNK):
        got = _ask_one(intent, instructions, cands[i:i + CHUNK])
        if got is not None:
            return got
    return None


def _ask_one(intent: str, instructions: str, cands: list[dict]) -> int | None:
    criteria = {str(c["i"]): _describe(c) for c in cands}
    criteria[NONE] = "どれも当てはまらない"
    load_env()
    client = TypeSafeClient()
    try:
        resp = client.system_one(
            state=f"画面上で押せる・入力できる要素の一覧。目的: {intent}",
            questions={"element": Choice(instructions=instructions, criteria=criteria)},
            model=MODEL,
        )
    except TypeSafeError as exc:
        events.emit("error", phase="ui", error=f"{type(exc).__name__}: {exc}",
                    title=intent)
        return None
    finally:
        close = getattr(client, "close", None)
        if close:
            close()
    a = resp.answers["element"]
    events.emit("verdict", phase="ui", model=resp.model, title=intent,
                input_tokens=resp.usage.input_tokens,
                answers={"element": a.choice, "conf": round(float(a.confidence), 3)})
    if a.choice == NONE:
        return None
    try:
        return int(a.choice)
    except ValueError:
        return None


def choose(page: Any, intent: str, instructions: str, cache_key: str) -> Any:
    """Return the element handle Jev picks for `intent`, or None.

    The cache holds the chosen element's own description, not a selector: on the
    next run the same description is looked for among the candidates, and Jev is
    asked again only when the page no longer offers it.
    """
    cands = page.evaluate(ENUMERATE, MAX_CANDIDATES) or []
    if not cands:
        return None
    remembered = _cache().get(cache_key)
    if remembered:
        for c in cands:
            if _signature(c) == remembered:
                return page.query_selector(f'[data-jev-pick="{c["i"]}"]')
    idx = _ask(intent, instructions, cands)
    if idx is None:
        return None
    for c in cands:
        if c["i"] == idx:
            _remember(cache_key, _signature(c))
            return page.query_selector(f'[data-jev-pick="{idx}"]')
    return None
