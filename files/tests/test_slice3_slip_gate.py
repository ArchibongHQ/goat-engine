"""Slice 3 slip gate (15 Dec 2026 board audit, phase 0 item 3).

slip_gate in the booking manifest, preflight and booker refuse when
it is absent, post-backfill overlap 70 / family 35 / band ceilings /
shortfall notes, handicap cap, blocking FAIL withholds hard and
cosmetic (non-blocking) FAIL is disclosed. Mocked only.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import create_whatsapp_jobs as wa  # noqa: E402
import preflight  # noqa: E402
import run_checklist  # noqa: E402
import slip_gate  # noqa: E402
import withheld_page  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


def leg(eid, odds=1.25, family="totals", market="Over/Under",
        outcome="Over 1.5"):
    return {"eventId": eid, "home": f"H{eid}", "away": f"A{eid}",
            "market": market, "market_family": family,
            "market_id": "18", "specifier": "total=1.5",
            "outcome": outcome, "odds": odds,
            "kickoff_wat": "2027-12-12T21:00:00+01:00",
            "c_hat": 95.0, "confidence": 95.0, "implied_prob": 88.0,
            "story_pick": {"market": market, "outcome": outcome},
            "story_disagrees": False, "lb_ev": 0.1,
            "ev_value": round(95.0 * odds - 100.0, 1)} # ev_value stamp: clean gate needs point EV > 0 (16 Dec soften)


def ah(eid, odds=1.4):
    return leg(eid, odds=odds, family="asian_handicap",
               market="Handicap", outcome="Away (+1.0)")


def sel(l):
    return {"eventId": l["eventId"], "odds": l["odds"],
            "_match": f"{l['home']} v {l['away']}",
            "_market": l["market"], "_outcome": l["outcome"],
            "_market_id": "18", "_kickoff_wat": l["kickoff_wat"]}


class TestManifestPreflightRefuseAbsent(unittest.TestCase):
    def test_slip_gate_and_booking_modules_in_manifest(self):
        manifest = json.load(open(os.path.join(
            FILES, "gate_modules_manifest.json")))
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        for name in ("slip_gate.py", "doctrine.py",
                     "slip_eligibility.py", "create_whatsapp_jobs.py",
                     "withheld_page.py"):
            self.assertIn(name, names)

    def test_preflight_fails_when_manifest_omits_slip_gate(self):
        with tempfile.TemporaryDirectory() as td:
            for label in ("repo", "live"):
                d = os.path.join(td, label)
                os.makedirs(d)
                json.dump({"modules": [], "import_closure": []},
                          open(os.path.join(
                              d, "gate_modules_manifest.json"), "w"))
            check = preflight.check_booking_gate_manifest(
                os.path.join(td, "repo"), os.path.join(td, "live"), None)
            self.assertEqual(check.status, "FAIL")
            self.assertIn("slip_gate.py", " ".join(check.notes))

    def test_booker_refuses_when_slip_gate_absent(self):
        old = booker._slip_gate_mod
        booker._slip_gate_mod = None
        try:
            with self.assertRaises(RuntimeError):
                booker.require_slip_gate()
            with self.assertRaises(RuntimeError):
                booker.apply_post_backfill_gate({}, {}, [], {}, CFG)
        finally:
            booker._slip_gate_mod = old


class TestPostBackfillCaps(unittest.TestCase):
    def test_family_35_default_and_handicap_combined(self):
        # 10 legs: 4 handicap split across two family spellings.
        legs = ([ah(f"a{i}") for i in range(2)]
                + [leg(f"b{i}", family="handicap_3way",
                       market="3-Way Handicap", outcome="Away (+1)")
                   for i in range(2)]
                + [leg(f"c{i}", family=f"fam{i}") for i in range(6)])
        rec = slip_gate.validate_post_backfill(
            "defensible_10", legs, requested=10, cfg=CFG)
        self.assertFalse(rec["ok"])
        self.assertIn("handicap cap", "; ".join(rec["violations"]))
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "defensible_10", [(l, sel(l)) for l in legs], 10, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertIn("handicap_cap", [r for _l, r in removed])
        self.assertIn("shortfall", rec["shortfall"])

    def test_family_35_general_but_themed_exempt(self):
        legs = [leg(f"e{i}", family="team_totals") for i in range(4)] \
            + [leg(f"x{i}", family=f"fam{i}") for i in range(6)]
        rec = slip_gate.validate_post_backfill(
            "defensible_10", legs, requested=10, cfg=CFG)
        self.assertFalse(rec["ok"])
        self.assertIn("family cap", "; ".join(rec["violations"]))
        # Lottery coverage ticket is concentration exempt
        # (Peter, 23 Dec 2026): same legs, no family cap.
        rec = slip_gate.validate_post_backfill(
            "lottery_ticket", legs, requested=10, cfg=CFG)
        self.assertNotIn("family cap", "; ".join(rec["violations"]))
        themed = [leg(f"m{i}", family="1x2", market="1X2",
                      outcome="Home") for i in range(10)]
        rec = slip_gate.validate_post_backfill(
            "match_result_10", themed, requested=10, cfg=CFG)
        self.assertTrue(rec["ok"], rec)

    def test_band_ceiling_enforced_and_shortfall_noted(self):
        legs = [leg(f"e{i}", odds=2.0, family=f"fam{i}")
                for i in range(8)]  # 256 > 200 ceiling
        rec = slip_gate.validate_post_backfill(
            "hundred_odds", legs, requested=8, cfg=CFG)
        self.assertFalse(rec["ok"])
        self.assertIn("band ceiling", "; ".join(rec["violations"]))
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "hundred_odds", [(l, sel(l)) for l in legs], 8, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertLessEqual(rec["total_odds"], 200)
        self.assertIn("band_ceiling", [r for _l, r in removed])
        self.assertIn("shortfall", rec["shortfall"])

    def test_short_ship_and_band_miss_carry_shortfall_note(self):
        legs = [leg(f"e{i}", odds=1.2) for i in range(3)]
        rec = slip_gate.validate_post_backfill(
            "three_odds", legs, requested=5, cfg=CFG)
        self.assertIn("shortfall", rec["shortfall"])
        self.assertIn("3/5", rec["shortfall"])

    def test_overlap_70_still_enforced(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the overlap cap as a fence. A slip sharing
        # every exact selection with another slip is reported
        # at 100 percent sharing and trimmed by nothing.
        base = [leg(f"e{i}") for i in range(10)]
        slips = {"value_picks": base, "lottery_ticket": base}  # OVERLAP_SLIP
        self.assertEqual(slip_gate.validate_overlap(slips), [])
        report = slip_gate.overlap_report(slips)
        self.assertEqual(
            report["value_picks"]["shared_with"],
            {"lottery_ticket": 10})
        self.assertEqual(report["value_picks"]["removals"], 0)
        self.assertFalse(report["value_picks"]["fence"])
        self.assertEqual(slip_gate.overlap_sharing(base, base),
                         (1.0, 10))
        kept, removed = slip_gate.enforce_overlap(slips)
        self.assertEqual((len(kept), len(removed)), (10, 0))

    def test_drop_reasons_allowed_in_checklist(self):
        self.assertTrue(run_checklist.drop_reason_allowed("handicap_cap"))
        self.assertTrue(run_checklist.drop_reason_allowed("band_ceiling"))


class TestBlockingWithholdCosmeticDisclosed(unittest.TestCase):
    ITEMS = [
        {"id": "book-verify", "blocking": True, "status": "FAIL",
         "evidence": "x"},
        {"id": "rep-deliver", "blocking": True, "status": "PENDING"},
        {"id": "wa-deliver", "blocking": True, "status": "PENDING"},
        {"id": "acq-enrich", "blocking": False, "status": "FAIL",
         "evidence": "cosmetic"},
    ]

    def test_delivery_decision(self):
        decision = withheld_page.delivery_decision(self.ITEMS)
        self.assertTrue(decision["withhold"])
        self.assertEqual([i["id"] for i in decision["blocking"]],
                         ["book-verify"])
        self.assertEqual([i["id"] for i in decision["cosmetic"]],
                         ["acq-enrich"])
        ok = withheld_page.delivery_decision(
            [i for i in self.ITEMS if i["id"] != "book-verify"])
        self.assertFalse(ok["withhold"])
        self.assertEqual([i["id"] for i in ok["cosmetic"]],
                         ["acq-enrich"])

    def test_whatsapp_creation_refuses_blocking_fail(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-15")
            os.makedirs(run)
            json.dump({"items": self.ITEMS},
                      open(os.path.join(run, "checklist.json"), "w"))

            class Args:
                run_dir = run
                date = "2026-12-15"
                board_at = fx_at = None
                crons_dir = td
                corrected = revised = force = False
                old_code = []
                fixtures_withheld = None
                feeling_lucky_at = None
            self.assertEqual(wa.create(Args()), 3)
            self.assertFalse(os.path.exists(
                os.path.join(run, "whatsapp_job_specs.json")))


if __name__ == "__main__":
    unittest.main()
