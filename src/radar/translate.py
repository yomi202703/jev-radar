"""Japanese renderings of the Chinese titles the site publishes.

Added 2026-12-05 at the owner's word. Only titles are translated: bodies are
never published, and a reader who opens an article has the browser's own
translation. Each title is translated once and kept in `translations`, keyed by
its exact text; the site shows the translation with the original one click
away (src/radar/site.py).

The default is Gemma 4 (2026-12-05): on the same titles m2m100 turned
科普向 into コップ and 美团 into 米団, and Gemma read them as a person would.
It reasons before answering, so it is given room for that (max_tokens).

The engine is Cloudflare Workers AI, on the account that already serves the
site, called with its own token (CLOUDFLARE_AI_TOKEN, Workers AI only). The
model is a setting, not a choice made here: `m2m100` is a translation model
that takes one text at a time; anything else is treated as a chat model and is
given titles in batches with a request for a JSON array back.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from . import store

DEFAULT_MODEL = "@cf/google/gemma-4-26b-a4b-it"
NEURON_RATES = {
    DEFAULT_MODEL: (9091, 27273),
    "@cf/cloudflare/clef": (21818, 0),
    "@cf/cloudflare/clef-flash": (3455, 0),
}
API_BASE = "https://api.cloudflare.com/client/v4"
BATCH = 10

HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
KANA = re.compile(r"[぀-ヿㇰ-ㇿｦ-ﾟ]")

SYSTEM = ("あなたは中国語のニュース見出しとフォーラムの投稿タイトルを日本語に訳す翻訳者です。"
          "自然な日本語の見出しにしてください。製品名・会社名・モデル名・コード・数字は原文のまま残します。"
          "訳文だけを返し、説明は書きません。")


def is_chinese(title: str) -> bool:
    """CJK ideographs and no kana: a Japanese title nearly always has kana."""
    return bool(HAN.search(title)) and not KANA.search(title)


def _looks_translated(src: str, ja: str) -> bool:
    if not ja or ja == src:
        return False
    if KANA.search(ja):
        return True
    # No kana at all: fine for a short title of names and numbers, not for one
    # that is still mostly ideographs - that is the source handed back.
    han = len(HAN.findall(ja))
    return han <= 0.6 * max(1, len(re.sub(r"\s", "", ja)))


def _text(res: dict) -> str:
    """The reply of a chat model, in either shape Workers AI answers with:
    its own (`response`) or the OpenAI-compatible one newer models use."""
    out = res.get("response")
    if out is None and res.get("choices"):
        choice = res["choices"][0]
        message = choice.get("message") or {}
        out = message.get("content")
        if not out:
            # A reasoning model that spent the whole budget thinking ends with
            # finish_reason "length" and no content. Names only, no text.
            print(f"  translate: empty reply, finish_reason={choice.get('finish_reason')} "
                  f"message keys={sorted(message)} usage={res.get('usage')}")
            return ""
    if out is not None and not isinstance(out, str):
        out = json.dumps(out, ensure_ascii=False)
    if out is None:
        # Names only, never content: enough to see which shape came back.
        print(f"  translate: unrecognised reply, keys={sorted(res)}")
    return out or ""


def neurons(model: str, usage: dict | None) -> float:
    into, out = NEURON_RATES.get(model, NEURON_RATES[DEFAULT_MODEL])
    usage = usage or {}
    return ((usage.get("prompt_tokens") or usage.get("input_tokens") or 0) * into
            + (usage.get("completion_tokens") or usage.get("output_tokens") or 0) * out) / 1e6


def _clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip().strip("「」\"'").strip()


class Client:
    def __init__(self, model: str, use: str = "translate") -> None:
        self.model = model
        self.use = use
        self.account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
        self._token = os.environ["CLOUDFLARE_AI_TOKEN"]
        self.base = os.environ.get("RADAR_CF_API_BASE", API_BASE).rstrip("/")
        self.calls = 0

    def _post(self, body: dict) -> dict:
        url = f"{self.base}/accounts/{self.account}/ai/run/{self.model}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        for attempt in range(4):
            req = urllib.request.Request(url, data=data, method="POST", headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            })
            self.calls += 1
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    result = json.loads(r.read().decode("utf-8"))["result"]
                self._count(result)
                return result
            except urllib.error.HTTPError as exc:
                # The body names the problem (an unknown model, a used-up free
                # allocation); it carries no credential.
                detail = exc.read().decode("utf-8", "replace")[:200]
                if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 ** attempt * 3)
                    continue
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
        raise RuntimeError("retries exhausted")

    def _count(self, result) -> None:
        try:
            store.add_neurons(self.use, neurons(self.model, result.get("usage")))
        except Exception as exc:
            print(f"  {self.use}: neurons not recorded ({type(exc).__name__})")

    def one(self, title: str) -> str:
        if "m2m100" in self.model:
            res = self._post({"text": title, "source_lang": "zh", "target_lang": "ja"})
            return _clean(res.get("translated_text", ""))
        res = self._post({"messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": title}], "max_tokens": 2048})
        return _clean(_text(res))

    def many(self, titles: list[str]) -> list[str]:
        if "m2m100" in self.model or len(titles) == 1:
            return [self.one(t) for t in titles]
        listing = "\n".join(f"{i}. {t}" for i, t in enumerate(titles, 1))
        res = self._post({"messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content":
                f"次の{len(titles)}件をそれぞれ訳し、訳文だけを同じ順の JSON 配列で返してください。\n"
                + listing}], "max_tokens": 4096 + 160 * len(titles)})
        text = _clean(_text(res))
        m = re.search(r"\[.*\]", text, flags=re.S)
        try:
            out = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            out = None
        if not isinstance(out, list) or len(out) != len(titles):
            return [self.one(t) for t in titles]
        return [_clean(str(x)) for x in out]


def candidates(days: int = 30) -> list[str]:
    from .site import published_titles
    seen, out = set(), []
    for title in published_titles(days):
        if title not in seen and is_chinese(title):
            seen.add(title)
            out.append(title)
    return out


def run(limit: int = 200, dry_run: bool = False, days: int = 30) -> dict:
    store.init()
    titles = candidates(days)
    model = os.environ.get("RADAR_TRANSLATE_MODEL") or DEFAULT_MODEL
    # A translation counts as done for the model that made it: changing the
    # model re-translates every title once, which is how two models are
    # compared on the same titles and how a better one replaces a worse one.
    with store.connect() as conn:
        done = {r[0] for r in conn.execute(
            "SELECT src FROM translations WHERE model = ?", (model,))}
    todo = [t for t in titles if t not in done]
    stats: dict = {"candidates": len(titles), "cached": len(titles) - len(todo),
             "todo": len(todo), "translated": 0, "failed": 0}
    if dry_run or not todo:
        print(f"translate: {stats}")
        for t in todo[:10]:
            print(f"  {t}")
        return stats
    if not (os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_AI_TOKEN")):
        print("translate: CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_AI_TOKEN がないので訳さない")
        return stats

    client = Client(model)
    todo = todo[:limit]
    stats["chars"] = sum(len(t) for t in todo)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    samples = []
    # The run's other steps (site, deploy, saving the database) come after this
    # one, so it stops on a clock rather than eat the job's time limit; what
    # it has done is already stored, and the rest waits for the next run.
    deadline = time.monotonic() + float(os.environ.get("RADAR_TRANSLATE_BUDGET", "900"))
    for i in range(0, len(todo), BATCH):
        if time.monotonic() > deadline:
            stats["stopped_at"] = i
            break
        batch = todo[i:i + BATCH]
        try:
            outs = client.many(batch)
        except Exception as exc:
            print(f"  translate: {str(exc)[:200]}")
            stats["failed"] += len(batch)
            if "HTTP 4" in str(exc) and "HTTP 429" not in str(exc):
                break  # a bad model name or token fails every batch the same way
            continue
        rows = []
        for src, ja in zip(batch, outs):
            if _looks_translated(src, ja):
                rows.append((src, ja, model, now))
                if len(samples) < 8:
                    samples.append((src, ja))
            elif ja.strip() == src.strip():
                # Mostly names and numbers ("GPT-5 与 Claude"): the model hands
                # it back as is. Kept as itself so it is not asked every hour;
                # the site shows no translation for it.
                rows.append((src, src, model, now))
                stats["same"] = stats.get("same", 0) + 1
            else:
                stats["failed"] += 1
                stats["rejected"] = stats.get("rejected", 0) + 1
        with store.connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO translations VALUES (?, ?, ?, ?)", rows)
        stats["translated"] += len(rows)
    stats["model"], stats["requests"] = model, client.calls
    print(f"translate: {stats}")
    for src, ja in samples:
        print(f"  {src}\n    → {ja}")
    return stats
