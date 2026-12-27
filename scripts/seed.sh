#!/usr/bin/env bash
# Seal this PC's state and hand it to the Actions runs as the `seed` release.
#
# Run once from Git Bash in the repository after it is on GitHub, and again
# only to start the runners over from this PC's database. Each run makes a new
# key: it goes straight into the STATE_KEY secret and is never printed or
# written down, so the copy already in the Actions cache becomes unreadable and
# the next run starts from this seed. Delete the cache entries first if you
# want that to happen at once (`gh cache delete --all`).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=.venv/Scripts/python.exe
[ -x "$PY" ] || PY=python3
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# A copy through SQLite's backup, not the file: the hourly task may be writing.
mkdir "$tmp/state"
"$PY" -I -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" \
  state/radar.db "$tmp/state/radar.db"
for f in github_seen.json discover.json ui_picks.json ui_plans.json design_follow.json \
         jev-ledger.jsonl jev-events.jsonl jev-cost-hourly.json; do
  [ -f "state/$f" ] && cp "state/$f" "$tmp/state/"
done

KEY=$(openssl rand -base64 48)
export KEY
tar -czf - -C "$tmp/state" . \
  | openssl enc -e -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KEY -out "$tmp/state.enc"
# Open it again before anything is uploaded.
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KEY -in "$tmp/state.enc" \
  | tar -tzf - | grep 'radar.db$' >/dev/null

printf %s "$KEY" | gh secret set STATE_KEY
unset KEY
if gh release view seed >/dev/null 2>&1; then
  gh release upload seed "$tmp/state.enc" --clobber
else
  gh release create seed "$tmp/state.enc" --title seed \
    --notes "Encrypted starting state for the Actions runs (see scripts/seed.sh)."
fi
echo "seed: $(stat -c %s "$tmp/state.enc") bytes uploaded, STATE_KEY set"
