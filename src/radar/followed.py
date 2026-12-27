from __future__ import annotations

import json
import os
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from . import orgs
from .paths import CONFIG, STATE

# Feed names that differ from the label and aliases of their roster entry.
FEED_ALIASES = {
    "allen institute for ai": "ai2",
    "eth zurich": "eth",
    "google deepmind": "google",
    "mit csail": "mit",
    "stanford hai": "stanford",
    "stanford sail": "stanford",
    "zhipu ai": "zhipu",
}
PRESS = {"The Information"}
COLLECTIVE = ("inference_stack", "devtool_vendor")
SUFFIXES = ("ai", "labs", "lab", "inc", "research", "technologiesinc", "corporation")
SHARED_HOSTS = (
    "github.com", "github.io", "huggingface.co", "medium.com", "substack.com", "notion.site",
    "notion.so", "google.com", "youtube.com", "x.com", "twitter.com", "linkedin.com", "facebook.com",
    "wikipedia.org", "wikidata.org", "arxiv.org", "reddit.com", "aliyuncs.com", "amazonaws.com",
    "termly.io", "iubenda.com", "openrouter.ai",
)


def norm(text: str) -> str:
    return "".join(c for c in (text or "").casefold() if c.isalnum())


def host(url: str) -> str:
    return urllib.parse.urlsplit(url or "").netloc.lower().removeprefix("www.")


def shared_host(name: str) -> bool:
    return any(name == shared or name.endswith("." + shared) for shared in SHARED_HOSTS)


# -------------------------------------------------------------------- state
def state_file() -> Path:
    return STATE / "discover.json"


def load_state() -> dict:
    try:
        return json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".discover-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def roster() -> list[dict]:
    committed = json.loads((CONFIG / "org_feeds.json").read_text(encoding="utf-8"))
    state = load_state()
    taken_off = set(state.get("rejected", {}))
    ids = {f.get("source_id") for f in committed}
    names = {norm(f.get("org") or "") for f in committed}
    added = [{**f, "ai_only": 1} for f in state.get("added", [])
             if f.get("source_id") not in ids and norm(f.get("org") or "") not in names]
    return [f for f in committed + added
            if not (f.get("auto") and norm(f.get("org") or "") in taken_off)]


def same(a: str, b: str) -> bool:
    return a == b or any(a == b + s or b == a + s for s in SUFFIXES)


@dataclass
class Followed:
    names: set[str] = field(default_factory=set)
    products: set[str] = field(default_factory=set)
    hosts: set[str] = field(default_factory=set)
    removed_hosts: set[str] = field(default_factory=set)
    off: dict[str, str] = field(default_factory=dict)

    def has(self, name: str) -> bool:
        n = norm(name)
        if not n or n in self.products:
            return True
        return any(same(n, k) or (min(len(k), len(n)) >= 5 and (n.startswith(k) or k.startswith(n)))
                   for k in self.names)

    def switched_off(self, name: str) -> str | None:
        n = norm(name)
        return next((why for k, why in self.off.items() if same(n, k)), None)


def _sources() -> list[str]:
    out = []
    for f in roster():
        if f.get("enabled", 1):
            out += [f.get("org") or "", f.get("name") or ""]
    for f in json.loads((CONFIG / "feeds.json").read_text(encoding="utf-8")):
        if f["source"] == "cases":
            out.append(f.get("org") or f["name"])
    for o in json.loads((CONFIG / "github_orgs.json").read_text(encoding="utf-8"))["orgs"]:
        out.append(o["org"])
    return [s for s in out if s]


def followed() -> Followed:
    result = Followed()
    records = orgs.load()

    def belongs(source: str) -> list[tuple[dict, str | None]]:
        out = []
        by_alias = FEED_ALIASES.get(source.casefold())
        for record in records:
            names = [record["label"], *record.get("aliases", ())]
            hit = next((n for n in names if same(norm(n), norm(source))), None)
            if hit or (by_alias == record["key"]):
                out.append((record, hit))
        return out

    for source in _sources():
        result.names.add(norm(source))
        for record, hit in belongs(source):
            if record["key"] in COLLECTIVE:
                if hit:
                    result.names.add(norm(hit))
                continue
            result.names.update(norm(n) for n in
                                (record["key"], record["label"], *record.get("aliases", ())))
            result.products.update(norm(n) for n in record.get("models", ()))
    for f in roster():
        if f.get("enabled", 1):
            for url in (f.get("url"), *(f.get("extra_urls") or [])):
                if url and not shared_host(host(url)):
                    result.hosts.add(host(url))
    for gone in load_state().get("rejected", {}).values():
        if not shared_host(host(gone["url"])):
            result.removed_hosts.add(host(gone["url"]))
    result.names.discard("")
    result.products.discard("")

    by_org: dict[str, list[dict]] = {}
    for f in roster():
        by_org.setdefault(f.get("org") or f.get("name") or "", []).append(f)
    for org, entries in by_org.items():
        why = next((f.get("disabled_reason") or f.get("disabled") for f in entries
                    if f.get("disabled_reason") or f.get("disabled")), None)
        if why and not any(f.get("enabled", 1) for f in entries) and not result.has(org):
            for record, _ in belongs(org):
                if record["key"] not in COLLECTIVE:
                    for n in (record["label"], *record.get("aliases", ())):
                        result.off[norm(n)] = why
            result.off[norm(org)] = why
    return result
