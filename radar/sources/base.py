"""Source protocol. Every source is independent: one failing never stops the run."""
from __future__ import annotations

import http.client
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from ..paths import CONFIG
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


INTERMEDIATES = {"sky.cs.berkeley.edu": CONFIG / "certs" / "sky.cs.berkeley.edu.pem"}


def tls_context(host: str) -> ssl.SSLContext | None:
    path = INTERMEDIATES.get(host)
    if path is None:
        return None
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(path))
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    return context


class _PerHostTLS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        context = tls_context(req.host.split(":")[0].lower())
        return self.do_open(http.client.HTTPSConnection, req,
                            context=context or ssl.create_default_context())


def get(url: str, *, accept: str = "application/json", timeout: int = 45,
        headers: dict[str, str] | None = None) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": accept, **(headers or {}),
    })
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    opened = (urllib.request.build_opener(_PerHostTLS()).open
              if host in INTERMEDIATES else urllib.request.urlopen)
    with opened(req, timeout=timeout) as r:
        return r.read()


def get_json(url: str, **kw: Any) -> Any:
    return json.loads(get(url, **kw).decode("utf-8", errors="replace"))


def get_text(url: str, **kw: Any) -> str:
    kw.setdefault("accept", "text/html,application/xhtml+xml")
    return get(url, **kw).decode("utf-8", errors="replace")
