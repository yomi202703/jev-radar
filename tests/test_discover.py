import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import discover, followed


def added(name, url):
    return {"source_id": f"s_auto_{followed.norm(name)}", "kind": "org_blog", "name": name,
            "url": url, "org": name, "enabled": 1,
            "auto": {"added": "2026-12-25", "via": "headline:money", "found": "", "evidence": ""}}


class TakenOffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        state = mock.patch.object(followed, "STATE", Path(folder.name))
        state.start()
        self.addCleanup(state.stop)
        followed.save_state({"added": [added("Lumenqa", "https://lumenqa.example/feed")]})

    def test_a_company_taken_off_is_not_proposed_under_a_variant_of_its_name(self):
        discover.remove(["Lumenqa"])
        leads = discover.Leads(followed.followed(), followed.load_state(), discover._now())
        for name in ("Lumenqa", "Lumenqa Labs", "Lumenqa AI", "Lumenqa, Inc."):
            leads.add(name, "headline:money", "")
        self.assertEqual([lead.name for lead in leads.ranked()], [])

    def test_a_blank_name_in_the_list_takes_off_the_others(self):
        self.assertEqual([gone["org"] for gone in discover.remove(["Lumenqa", " "])], ["Lumenqa"])


if __name__ == "__main__":
    unittest.main()
