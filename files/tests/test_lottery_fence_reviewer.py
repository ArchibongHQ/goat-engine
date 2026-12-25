"""Separate reviewer probes for the Option A lottery fence.

Written by the reviewer, not the branch author. Each test states
the approved spec (17 Dec 2026, story rule updated 23 Dec 2026):
Lottery odds 1.10 to 2.50, confidence at least 50, story
disagreement printed as a speculative label rather than a fence,
lb_ev at least -0.35, ships short; bind drift over 25 percent
drops with backfill or bound re-evaluation; confidence versus
de-vigged implied over 25 points quarantines, recorded. The
already-booked Overnight record is the one exception.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import leg_parity as parity  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import slip_gate  # noqa: E402
from engine import goat_verifier  # noqa: E402

CFG = slip_builder.load_config()


def leg(eid="e1", odds=1.80, conf=62.0, implied=None, lb_ev=-0.10,
        aligned=True):
    if implied is None:
        implied = round(100.0 / odds, 2)
    return {
        "eventId": eid, "home": "Home", "away": "Away",
        "league": "Premier League", "verdict": "SELECTION",
        "market": "Over/Under", "market_family": "totals",
        "market_id": "18", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": odds,
        "confidence": conf, "c_hat": conf,
        "confidence_calibrated": conf,
        "implied_prob": implied,
        # Edge claim agrees with confidence and odds (Q4/Q17).
        "value_edge": round(conf - 100.0 / odds, 2),
        "ev_value": round(conf * odds - 100.0, 1),
        "lb_ev": lb_ev,
        "lb_chance": round((lb_ev + 1.0) / odds, 4),
        "lb_basis": parity.LB_BASIS,
        "kickoff_wat": "2027-12-12T21:00:00+01:00",
        "ranking_penalty_pts": 0.0, "combined_score": conf,
        "thin_data": False,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 2.5"} if aligned else
        {"market": "1X2", "outcome": "Home"},
        "story_disagrees": not aligned,
        "odds_age_hours": 1.0,
        # Exact-leg SUPPORTED audit stamp (Q4/Q17, PR855 pattern).
        "goal_verifier": {"action": "KEEP",
            "evidence_audit": {"verdict": "SUPPORTED",
                "audited_market": "Over/Under",
                "audited_specifier": "total=2.5",
                "audited_outcome": "Over 2.5",
                "audited_odds": odds}},
    }


def sel(l, odds=None):
    return {"eventId": l["eventId"],
            "odds": l["odds"] if odds is None else odds}


AJAX = lambda: leg("ajax", odds=65.0, conf=1.9, implied=1.4,  # noqa: E731
                   lb_ev=-0.20, aligned=False)
CS = lambda: leg("cs", odds=1.23, conf=37.0, implied=78.0,  # noqa: E731
                 lb_ev=-0.30)


class TestMissingFieldsFailClosed(unittest.TestCase):
    def test_missing_implied_cannot_evade_quarantine(self):
        # Confidence 95 at odds 2.40 implies a gap near 55 points
        # against any de-vigged price near 40. Deleting the
        # implied field must not make the leg admissible: the
        # quarantine is unproven, so admission fails closed.
        v = leg(odds=2.40, conf=95.0, implied=40.0, lb_ev=0.50)
        self.assertTrue(parity.coherence_quarantined(v))
        v["implied_prob"] = None
        self.assertFalse(parity.slip_admission_ok("steady_2", v))
        self.assertFalse(
            parity.slip_admission_ok("lottery_ticket", v))
        self.assertIsNotNone(parity.bound_admission_reason(
            "steady_2", copy.deepcopy(v), 2.40))

    def test_missing_analysed_odds_cannot_evade_drift(self):
        # No analysed price means drift is unjudgeable. A bound
        # leg must not book on an unknown drift.
        v = leg()
        v["odds"] = None
        self.assertIsNotNone(parity.bound_admission_reason(
            "lottery_ticket", copy.deepcopy(v), 2.40))
        self.assertIsNotNone(parity.bound_admission_reason(
            "steady_2", copy.deepcopy(v), 1.80))

    def test_percent_string_confidence_fails_closed(self):
        v = leg()
        v["confidence"] = "62%"
        v["c_hat"] = "62%"
        self.assertFalse(parity.lottery_fence(v)[0])


class TestCategoryAliasesAtGate(unittest.TestCase):
    def test_gate_fences_lottery_under_alias_names(self):
        # leg_parity normalises category names; the post-backfill
        # gate must judge the same slip the same way, including
        # split parts and display names.
        for cat in ("lottery_ticket_part1", "Lottery ticket",
                    "lottery"):
            kept, removed, _r = slip_gate.enforce_post_backfill(
                cat, [(AJAX(), sel(AJAX()))], 1, CFG)
            self.assertEqual(kept, [], cat)
            self.assertEqual(removed[0][1], "lottery_fence", cat)

    def test_gate_overnight_alias_matches_admission(self):
        # Admission exempts the Overnight record under its alias
        # names; the gate must not then remove the same leg as
        # quarantined. One definition, both places.
        for cat in ("Overnight", "overnight_part1"):
            kept, removed, _r = slip_gate.enforce_post_backfill(
                cat, [(CS(), sel(CS()))], 1, CFG)
            self.assertEqual(len(kept), 1, (cat, removed))


class TestOvernightScope(unittest.TestCase):
    def test_fresh_overnight_leg_is_not_exempt(self):
        # The exception is the already-booked record. A leg with
        # no early-pass booking behind it gets no exemption.
        v = CS()
        self.assertFalse(v.get("early_pass_done"))
        self.assertFalse(parity.slip_admission_ok("overnight", v))
        self.assertIsNotNone(parity.bound_admission_reason(
            "overnight", copy.deepcopy(v), 2.40))

    def test_overnight_lookalike_name_not_exempt(self):
        self.assertFalse(
            parity.slip_admission_ok("overnight_2", CS()))


class TestRefillPaths(unittest.TestCase):
    def test_refill_rejudges_current_legs(self):
        # A fence-failing leg already sitting in current must not
        # ride through refill untouched.
        out = booker.refill_slip(
            [(AJAX(), sel(AJAX()))], [],
            lambda c: (sel(c), None, {}),
            want_legs=1, max_legs=1,
            category="lottery_ticket", cfg=CFG)
        self.assertEqual(out["legs"], [])
        self.assertTrue(out["drops"])

    def test_refill_part_category_records_fence_reason(self):
        out = booker.refill_slip(
            [], [AJAX()], lambda c: (sel(c), None, {}),
            want_legs=1, max_legs=1,
            category="lottery_ticket_part1", cfg=CFG)
        self.assertEqual(out["legs"], [])
        self.assertEqual(out["drops"][0]["reason"],
                         "lottery_fence")

    def test_refill_bound_out_of_band_backfills(self):
        cand = leg("cand", odds=2.40, conf=62.0,
                   lb_ev=-0.05)
        good = leg("good", odds=1.80, conf=62.0,
                   lb_ev=-0.05)
        good["ranking_penalty_pts"] = 1.0

        def binder(c):
            return sel(c, odds=2.60 if c["eventId"] == "cand"
                       else 1.80), None, {}

        out = booker.refill_slip(
            [], [cand, good], binder, want_legs=1, max_legs=1,
            category="lottery_ticket", cfg=CFG)
        self.assertEqual([l["eventId"] for l, _s in out["legs"]],
                         ["good"])
        reasons = [d["reason"] for d in out["drops"]
                   if d["eventId"] == "cand"]
        self.assertEqual(reasons, ["lottery_fence"])


class TestBoundPriceJudgement(unittest.TestCase):
    def test_validate_flags_clean_leg_shortened_past_floor(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the clean floor as a fence. Bound 1.60 on
        # analysed 2.00 is 20 percent drift, inside the drift
        # fence, and the repriced lb_ev breaks the former clean
        # floor. Validate no longer fails the slip for that:
        # the leg is retained, the gate record labels it with
        # the literal words cautious value margin below at the bound price,
        # and enforce stamps below_clean_floor with its ranking
        # penalty. The Lottery sanity fence is unchanged and
        # is judged by the neighbouring tests.
        v = leg(odds=2.00, lb_ev=-0.20)
        record = slip_gate.validate_post_backfill(
            "steady_2", [(copy.deepcopy(v), sel(v, 1.60))], 1, CFG)
        self.assertTrue(record["ok"], record)
        self.assertEqual(record["violations"], [])
        self.assertIn("cautious value margin below", record["lottery_label"])
        kept, removed, gate = slip_gate.enforce_post_backfill(
            "steady_2", [(copy.deepcopy(v), sel(v, 1.60))], 1, CFG)
        self.assertEqual(len(kept), 1)
        self.assertEqual(removed, [])
        self.assertTrue(gate["ok"], gate)
        self.assertIn("cautious value margin below", gate["lottery_label"])
        shipped = kept[0][0]
        self.assertTrue(shipped["below_clean_floor"])
        self.assertGreater(shipped["clean_floor_penalty_pts"], 0)

    def test_audit_judges_lottery_at_bound_odds(self):
        # Analysed 1.80 passes the fence; bound 2.60 does not.
        # The shipped audit must judge the price that shipped.
        v = leg()
        shipped = dict(copy.deepcopy(v), bound_odds=2.60,
                       parity={"bound_odds": 2.60, "ok": True})
        slips = [{"name": "lottery_ticket",
                  "category": "lottery_ticket",
                  "legs": [shipped],
                  "notes": ["cautious value margin below labelled"]}]
        violations = parity.audit_shipped_legs(slips, [v])
        self.assertTrue(any("lottery fence" in x
                            for x in violations), violations)

    def test_drift_boundary_admits_but_fence_still_judges(self):
        # Exactly 25 percent drift down to 1.35: drift admits,
        # the Lottery fence at the bound price still rejects on
        # repriced lb_ev. Confidence 60 keeps the analysed leg
        # inside the fence and puts the bound lb_ev below it.
        v = leg(conf=60.0)
        self.assertEqual(
            parity.bound_admission_reason(
                "lottery_ticket", copy.deepcopy(v), 1.35),
            "lottery_fence")


class TestDropVocabulary(unittest.TestCase):
    def test_new_reasons_allowed_everywhere_drops_are_judged(self):
        # Fence drops land in booking unmatched. Every judge of
        # that vocabulary must accept the new reasons, or a
        # recorded drop withholds the board as unexplained.
        for reason in ("bind_drift", "coherence_quarantine",
                       "lottery_fence"):
            self.assertTrue(
                run_checklist.drop_reason_allowed(reason), reason)
            self.assertTrue(
                goat_verifier._drop_reason_allowed(reason), reason)

    def test_drop_summary_counts_fence_reasons(self):
        drops = [{"eventId": "a", "reason": "bind_drift",
                  "stage": "bind"},
                 {"eventId": "b", "reason": "lottery_fence",
                  "stage": "backfill"},
                 {"eventId": "a", "reason": "bind_drift",
                  "stage": "backfill"}]
        summary = booker.drop_summary(drops)
        self.assertEqual(summary["by_reason"],
                         {"bind_drift": 2, "lottery_fence": 1})
        self.assertEqual(summary["instances"], 3)


class TestLegacyBooker(unittest.TestCase):
    def test_book_main_fence_fails_closed_without_parity(self):
        # If leg_parity cannot import, the legacy booker must
        # refuse or drop, never book unfenced. The guard must
        # not skip the fence when the module is missing.
        with open(os.path.join(FILES, "book_main_slips.py")) as fh:
            src = fh.read()
        self.assertNotIn(
            "if sel is not None and _parity_mod is not None:",
            src)


class TestStoryAndBoundaries(unittest.TestCase):
    def test_story_flag_alone_does_not_align(self):
        # The fall-through flag alone is not alignment proof,
        # with or without a recorded story disagreement. Only a
        # story pick that matches the leg aligns it.
        # Test-change-reason: Peter, 23 Dec 2026, story
        # disagreement is a printed speculative label on Lottery,
        # not a pool drain, so the sanity fence passes in both
        # states while alignment itself stays false and the label
        # appears only when disagreement is recorded.
        v = leg(aligned=False)
        v["story_aligned_fallthrough"] = True
        v["story_disagrees"] = True
        self.assertFalse(parity.story_aligned(v))
        self.assertTrue(parity.lottery_fence(v)[0])
        self.assertIn("story_unaligned",
                      slip_builder.lottery_speculative_labels(v))
        v["story_disagrees"] = False
        self.assertFalse(parity.story_aligned(v))
        self.assertTrue(parity.lottery_fence(v)[0])
        self.assertNotIn("story_unaligned",
                         slip_builder.lottery_speculative_labels(v))

    def test_exact_boundaries_admit(self):
        for odds, conf, lb in ((1.10, 50.0, -0.35),
                               (2.50, 50.0, -0.35)):
            v = leg(odds=odds, conf=conf, implied=conf - 5.0,
                    lb_ev=lb)
            self.assertTrue(parity.lottery_fence(v)[0],
                            (odds, conf, lb))
        at = leg(conf=75.0, implied=50.0)
        self.assertFalse(parity.coherence_quarantined(at))


class TestStoryProofProjection(unittest.TestCase):
    """17 Dec live defect: slips.json legs carried no story proof,
    so the booker fence dropped 27 of 38 admitted Lottery legs."""

    def test_projected_leg_still_passes_fence(self):
        import build_report
        v = leg()
        for proj in (slip_builder.leg_object, build_report._leg_object):
            out = proj(v)
            self.assertTrue(parity.lottery_fence(out)[0],
                            (proj.__module__, parity.lottery_fence(out)))


if __name__ == "__main__":
    unittest.main()
