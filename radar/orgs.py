from __future__ import annotations

import json
from typing import Any

from .paths import CONFIG

_ORGS_PATH = CONFIG / "orgs.json"


def load() -> list[dict[str, Any]]:
    data = json.loads(_ORGS_PATH.read_text(encoding="utf-8"))
    return [o for o in data["orgs"] if o.get("key")]


def save(orgs: list[dict[str, Any]]) -> None:
    data = json.loads(_ORGS_PATH.read_text(encoding="utf-8"))
    data["orgs"] = orgs
    _ORGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
