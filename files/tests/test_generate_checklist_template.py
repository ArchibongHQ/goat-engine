"""Tests for generate_checklist_template.py (F-257 class: the checklist
template's approved-slip list drifting from slips_config.json). One test
per failure mode; all fixtures are temp dirs — the real repo files are
only read, never written, except in the final test which --check's them."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import generate_checklist_template as gen  # noqa: E402


def _config(tmp, approved, displays):
    cfg = {"approved_slips": approved,
           "categories": [{"name": n, "display": d}
                          for n, d in zip(approved, displays)]}
    path = os.path.join(tmp, "slips_config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    return path


def _template(tmp, slip_build_title, slip_build_verify, extra=True):
    tpl = {"created": "2026-12-01",
           "items": [{"blocking": True, "id": "slip-build", "rule": "Plan §14",
                      "stage": "C. Slips & booking",
                      "title": slip_build_title, "verify": slip_build_verify}]}
    if extra:
        tpl["items"].append({"blocking": False, "id": "other",
                             "title": "untouched item", "verify": "keep me"})
    path = os.path.join(tmp, "run_checklist.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(tpl, f, indent=2)
    return path


STALE_TITLE = ("Slip construction: 10 categories, max 40 legs each, one leg "
               "per match, ranked by combined score (3 odds by c_hat); no "
               "Agree/Modify slips, no All-selections slip")
STALE_VERIFY = ("slips.json: leg counts <=40, unique eventIds per slip, "
                "categories match the approved 10, legs ranked by combined "
                "score (3 odds by c_hat — carried as the leg's confidence "
                "field), no banned category names.")


class GenerateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.approved = ["three_odds", "hundred_odds", "xg_10"]
        self.displays = ["3 odds", "100 odds", "xG 10"]
        self.cfg = _config(self.tmp, self.approved, self.displays)

    def test_check_catches_hand_staled_template(self):
        """The F-257 shape: template says 10, config says 11 — --check
        fails naming the disagreement (seeded-fault proof for preflight)."""
        tpl = _template(self.tmp, STALE_TITLE, STALE_VERIFY)
        # A staler: claim 10 while the config approves 3 — the count
        # disagreement is what --check must name.
        rc = gen.main(["--config", self.cfg, "--template", tpl, "--check"])
        self.assertEqual(rc, 1)

    def test_check_catches_missing_slip_by_name(self):
        """A template that names 10 of 11 slips is caught even when its
        count is right — the verify text must carry the approved list."""
        tpl = _template(self.tmp,
                        "Slip construction: 3 categories, max 40 legs each, one leg per match, ranked by combined score (3 odds by c_hat); no Agree/Modify slips, no All-selections slip",
                        "slips.json: leg counts <=40, unique eventIds per slip, categories match the approved 3 (3 odds, 100 odds), legs ranked by combined score (3 odds by c_hat — carried as the leg's confidence field), no banned category names.")
        rc = gen.main(["--config", self.cfg, "--template", tpl, "--check"])
        self.assertEqual(rc, 1)

    def test_generate_fixes_stale_template_and_check_passes(self):
        tpl = _template(self.tmp, STALE_TITLE, STALE_VERIFY)
        rc = gen.main(["--config", self.cfg, "--template", tpl])
        self.assertEqual(rc, 0)
        with open(tpl, encoding="utf-8") as f:
            out = json.load(f)
        sb = next(i for i in out["items"] if i["id"] == "slip-build")
        self.assertIn("3 categories", sb["title"])
        for name in self.displays:
            self.assertIn(name, sb["verify"])
        self.assertEqual(gen.main(["--config", self.cfg, "--template", tpl,
                                   "--check"]), 0)

    def test_generate_preserves_other_items_and_marks_generated(self):
        tpl = _template(self.tmp, STALE_TITLE, STALE_VERIFY, extra=True)
        gen.main(["--config", self.cfg, "--template", tpl])
        with open(tpl, encoding="utf-8") as f:
            out = json.load(f)
        other = next(i for i in out["items"] if i["id"] == "other")
        self.assertEqual(other, {"blocking": False, "id": "other",
                                 "title": "untouched item", "verify": "keep me"})
        self.assertTrue(out["_generated"].startswith("GENERATED"))
        self.assertEqual(out["_generated_from"], "slips_config.json approved_slips")

    def test_generate_is_idempotent(self):
        tpl = _template(self.tmp, STALE_TITLE, STALE_VERIFY)
        gen.main(["--config", self.cfg, "--template", tpl])
        first = open(tpl, encoding="utf-8").read()
        gen.main(["--config", self.cfg, "--template", tpl])
        self.assertEqual(first, open(tpl, encoding="utf-8").read())

    def test_approved_slip_without_display_name_fails(self):
        bad = os.path.join(self.tmp, "bad_config.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"approved_slips": ["three_odds", "ghost_slip"],
                       "categories": [{"name": "three_odds", "display": "3 odds"}]}, f)
        tpl = _template(self.tmp, STALE_TITLE, STALE_VERIFY)
        rc = gen.main(["--config", bad, "--template", tpl, "--check"])
        self.assertEqual(rc, 1)

    def test_goal_rush_cap_50_derived_from_config(self):
        cfg = {"approved_slips": ["three_odds", "goal_rush"],
               "categories": [
                   {"name": "three_odds", "display": "3 odds", "max_legs": 5},
                   {"name": "goal_rush", "display": "Goal Rush", "max_legs": 50}]}
        item = gen.slip_build_item(["3 odds", "Goal Rush"], gen.slip_caps(cfg))
        self.assertIn("max 50 legs each (Goal Rush; others per config)",
                      item["title"])
        self.assertIn("leg counts <=50", item["verify"])

    def test_repo_template_matches_repo_config(self):
        """Guards the committed state: the repo's own template agrees
        with its own slips_config.json (11 slips)."""
        rc = gen.main(["--config", os.path.join(FILES, "slips_config.json"),
                       "--template", os.path.join(FILES, "run_checklist.json"),
                       "--check"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
