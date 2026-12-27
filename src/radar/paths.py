from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).resolve().parent / "tables"
OUT = ROOT / "out"
STATE = ROOT / "state"
DB = STATE / "radar.db"
PROFILE = STATE / "browser-profile"

def load_env() -> None:
    """Read KEY=VAL / export KEY=VAL from .env into os.environ (no overwrite)."""
    # Keep imports safe for commands that only read local data.
    from . import jev_ledger
    jev_ledger.install()
    for d in (OUT, STATE):
        d.mkdir(parents=True, exist_ok=True)
    for candidate in (ROOT / ".env", ROOT.parent / "API.env"):
        if not candidate.exists():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:]
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))
    # The SDK reads TYPESAFE_API_KEY; the user's key file names it JEV_API_KEY.
    if not os.environ.get("TYPESAFE_API_KEY") and os.environ.get("JEV_API_KEY"):
        os.environ["TYPESAFE_API_KEY"] = os.environ["JEV_API_KEY"]
