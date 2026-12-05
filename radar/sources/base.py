"""Source protocol. Every source is independent: one failing never stops the run."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from ..store import Item

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")


class AuthRequired(RuntimeError):
    """The source needs a logged-in browser profile that is missing or expired."""


@dataclass
class Source:
    name: str
    fetch: Callable[[], list[Item]]
    requires_auth: bool = False
    note: str = ""
    # "fast" sources move within the hour and are polled hourly; "slow" ones
    # publish on a daily rhythm and gain nothing from being hit more often.
    cadence: str = "slow"


def get(url: str, *, accept: str = "application/json", timeout: int = 45,
        headers: dict[str, str] | None = None) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": accept, **(headers or {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_json(url: str, **kw: Any) -> Any:
    return json.loads(get(url, **kw).decode("utf-8", errors="replace"))


def get_text(url: str, **kw: Any) -> str:
    kw.setdefault("accept", "text/html,application/xhtml+xml")
    return get(url, **kw).decode("utf-8", errors="replace")
