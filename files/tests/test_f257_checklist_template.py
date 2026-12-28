#!/usr/bin/env python3
"""F-257 (10 Dec 2026): the checklist template's slip-build approved
list is stale (10 slips, no xG 10) vs the Peter-ordered 11-slip
structure — every board carrying xG 10 FAILs slip-build; and
slips_config.json carries a stale Overnight code literal (S4J5NU).

The code check (run_checklist.APPROVED_CATEGORIES) already carries
the 11; the drift was in the TEMPLATE (run_checklist.json title/verify
still said "10 categories" / "approved 10") and in the overnight
note's stale code literal. This test pins the template text, the
template/code/config agreement on the slips, and the absence of
the stale literal.

Rebased 11 Dec 2026 onto the Phase 4 13-slip structure (slips_config
2.5: Top 5 added, Peter 10 Dec 2026 ~19:50 WAT): the template, the
code list and the config now agree on 13 slips. The overnight note
keeps the F-257 journal pointer ("early_codes.json / the booking
journal") on the 2.5 note text.

Run targeted only:
    cd files && python3 -m unittest tests.test_f257_checklist_template -v
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location(
    "run_checklist", os.path.join(STAGE, "run_checklist.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def _load_json(name):
    with open(os.path.join(STAGE, name), encoding="utf-8") as f:
        return json.load(f)


def _template_item(items, item_id):
    for it in items:
        if it.get("id") == item_id:
            return it
    raise AssertionError("template item %r not found" % item_id)


class TestChecklistTemplateThirteenSlips(unittest.TestCase):
    def test_template_says_twenty_six(self):
        # Test-change-reason: Peter added Best 40 five optional
        # categories 28 Dec 2026, twenty-six active. Template is generated
        # from slips_config.json so the count can never drift again.
        template = _load_json("run_checklist.json")
        slip_build = _template_item(template["items"], "slip-build")
        self.assertIn("26 categories", slip_build["title"])
        self.assertIn("approved 26", slip_build["verify"])
        self.assertNotIn("approved 11", slip_build["verify"])
        self.assertNotIn("11 categories", slip_build["title"])

    def test_code_config_template_agree_on_twenty_six(self):
        # Test-change-reason: Peter 28 Dec 2026 Best 40 five.
        # run_checklist.py code list (display names) -> normalized names
        # must equal slips_config.json approved_slips exactly, in order.
        cfg = _load_json("slips_config.json")
        self.assertEqual(len(rc.APPROVED_CATEGORIES), 26)
        self.assertIn("Banker Treble", rc.APPROVED_CATEGORIES)
        self.assertIn("NONSENIOR", rc.APPROVED_CATEGORIES)
        self.assertIn("xG 10", rc.APPROVED_CATEGORIES)
        self.assertIn("Overnight", rc.APPROVED_CATEGORIES)
        normalized = [rc.SLIP_DISPLAY_TO_NORMALIZED[d]
                      for d in ("3 odds", "3.0 Odds Enhanced", "Double Pick", "Steady 5", "Bold 10",
                                "Bold 20", "Long 50", "Long 100+",
                                "Goal Rush", "Corners Rush 10", "Halves 10",
                                "Value Picks", "Banker Treble",
                                "Clean Sheet", "Single Pick",
                                "Singles Basket (separate codes)",
                                "EV+ Six",
                                "Lottery ticket",
                                "xG 10", "NONSENIOR", "Overnight",
                                "Oracle only Best 40",
                                "GOAT only Best 40",
                                "Oracle and GOAT Best 40",
                                "Oracle and GOAT Agreement 40",
                                "Arbiter Best 40")]
        self.assertEqual(normalized, cfg["approved_slips"])

    def test_approved_internal_is_exactly_the_approved_twenty_six(self):
        # The display map also carries retired names so old boards can
        # be resolved. Resolving a name must not approve it: the
        # internal approved set is the approved 26 and nothing else.
        # Test-change-reason: Peter 28 Dec 2026 Best 40 five.
        cfg = _load_json("slips_config.json")
        self.assertEqual(rc.APPROVED_INTERNAL, set(cfg["approved_slips"]))
        self.assertEqual(len(rc.APPROVED_INTERNAL), 26)
        for retired in ("top_5", "hundred_odds",
                        "thousand_odds", "twenty_thousand_odds",
                        "defensible_10", "match_result_10"):
            self.assertNotIn(retired, rc.APPROVED_INTERNAL)


class TestOvernightNoteHasNoStaleCode(unittest.TestCase):
    def test_no_s4j5nu_literal(self):
        with open(os.path.join(STAGE, "slips_config.json"),
                  encoding="utf-8") as f:
            raw = f.read()
        self.assertNotIn("S4J5NU", raw)

    def test_overnight_note_points_at_journal(self):
        cfg = _load_json("slips_config.json")
        note = [c["note"] for c in cfg["categories"]
                if c["name"] == "overnight"][0]
        self.assertIn("early_codes.json", note)
        self.assertIn("booking journal", note)
