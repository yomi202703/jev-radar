import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from radar import schedule, site


class RecordTests(unittest.TestCase):
    def test_the_last_publication_stays_shown_when_no_full_run_followed_for_over_a_week(self):
        now = datetime(2026, 12, 25, 12, tzinfo=schedule.JST)
        last = schedule.stamp(now - timedelta(days=9))
        github = schedule.GitHub(
            "o/r", "t", run_id=2, clock=lambda: now,
            transport=lambda *_: (200, {}, b'{"workflow_runs": []}'))
        with tempfile.TemporaryDirectory() as state, patch.object(site, "STATE", Path(state)):
            path = Path(state) / "full_runs.json"
            path.write_text(json.dumps({"since": last, "seen": [], "runs": {
                "1": {"started": last, "published": last, "ended": last}}}), encoding="utf-8")
            schedule.record(github, path, full_now=False)
            shown = site._run_state()
        self.assertIn('全収集の最後の公開 <time datetime="2026-12-16T12:00+09:00">', shown)


if __name__ == "__main__":
    unittest.main()
