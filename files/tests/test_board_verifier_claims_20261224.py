"""Board verifier claim regressions, 24 December 2026.

Replay of the 01:43 Nigerian time producer verdict: one hundred
and eight failures over fifty one fixtures. Every class is
proven here in miniature, with a negative control beside each
lawful case so no fence is weakened to make the board pass.

- Forty one thin truth and forty final thin failures: the
  published story score was forty five to sixty five and thin
  was false, while the legacy verdict score preserved for audit
  was ten to thirty five. The verifier took the lowest score
  across both rubrics, against the F-345 rule that the
  published story score is the one authoritative score.
- Twenty booked leg odds failures: every leg was a lawful
  category alternative leg, for example a three odds Over 1.5
  leg or a halves family best line, beside a different final
  pick. The verifier compared odds without checking leg
  identity, and the producer projection stripped the
  alternative proof fields the slip builder stamped.
- Three booked legs not eligible: labelled Lottery booking
  safety legs, lawful under the 23 December 2026 fallback.
  The projection stripped the label.
- Two eligibility unstamped: No bet rows with no
  slip_eligible key at all, so the explicit undecided gate
  state the verifier allows never existed on the row.
- One repetition collapse: the ratio counted the eight
  optional categories plus Lottery and Singles Basket, which
  are exempt from the overlap cap. Scoped to the categories
  the cap binds, the ratio was 1.40, not 2.06.
- One thin tier mismatch: a stale thin tier beside a false
  thin stamp and a published score of fifty five. Promotion
  filled the tier only when blank, so the stale tier stood.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_board_verifier as verifier
import arbiter_producer as producer

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 24, 2, 0, tzinfo=WAT)


def row(index=0, **over):
    base = {
        "eventId": "sr:match:%d" % index,
        "home": "Home %d" % index, "away": "Away %d" % index,
        "kickoff_wat": (NOW + timedelta(hours=5)).isoformat(),
        "verdict": "SELECTION", "market": "Away O/U",
        "specifier": "total=1.5", "outcome": "Over 1.5",
        "odds": 1.81, "confidence": 70.0,
        "data_score_published": 55.0, "story_data_100": 55.0,
        "verdict_data_score": 25.0, "story_thin_data": False,
        "data_tier": "full", "thin_data": False,
        "slip_eligible": True, "gate_labels": [],
        "arbiter": {"mode": "live", "chosen_engine": "goat",
                    "final_pick": {
                        "event_id": "sr:match:%d" % index,
                        "market": "Away O/U",
                        "specifier": "total=1.5",
                        "outcome": "Over 1.5", "odds": 1.81,
                        "chosen_engine": "goat",
                        "thin_data": False,
                        "data_tier": "full"}},
        "headline_market": "Away O/U",
        "headline_outcome": "Over 1.5",
        "booking_trace": {"state": "in_slip_pool"},
    }
    base.update(over)
    return base


def record(rows):
    finals = [dict(r["arbiter"]["final_pick"]) for r in rows]
    return {"final_picks": finals,
            "summary": {"producer_faults": 0,
                        "factcheck_needed": 1,
                        "factcheck_ran": 1,
                        "factcheck_failed": 0},
            "fixtures": [{"event_id": f["event_id"],
                          "final_pick": f} for f in finals]}


def codes(result):
    return [f["code"] for f in result["failures"]]


def leg(r, **over):
    base = {"event_id": r["eventId"], "market": r["market"],
            "specifier": r["specifier"],
            "outcome": r["outcome"], "odds": r["odds"],
            "thin_data": False}
    base.update(over)
    return base


class ThinTruthBasis(unittest.TestCase):
    def test_legacy_score_does_not_override_published(self):
        rows = [row()]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertNotIn("thin_truth_mismatch", codes(result))
        self.assertNotIn("final_thin_mismatch", codes(result))
        self.assertEqual(
            verifier.reconcile_thin(rows[0])["data_score_published"],
            55.0)
        self.assertFalse(
            verifier.reconcile_thin(rows[0])["thin_data"])

    def test_published_thin_still_fails(self):
        rows = [row(data_score_published=35.0,
                    story_data_100=35.0,
                    verdict_data_score=65.0)]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertIn("thin_truth_mismatch", codes(result))
        self.assertIn("final_thin_mismatch", codes(result))

    def test_legacy_only_thin_still_fails(self):
        rows = [row()]
        for key in ("data_score_published", "story_data_100"):
            del rows[0][key]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertIn("thin_truth_mismatch", codes(result))

    def test_story_thin_flag_still_fails_when_unstamped(self):
        rows = [row(story_thin_data=True)]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertIn("thin_truth_mismatch", codes(result))

    def test_generic_data_score_does_not_override_published(self):
        # The generic data_score key alone is a different score,
        # so it sits in the legacy tier. A published score of
        # fifty five beside a generic score of twenty five is
        # not thin.
        rows = [row(data_score=25.0)]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertNotIn("thin_truth_mismatch", codes(result))
        self.assertEqual(
            verifier.reconcile_thin(rows[0])["data_score_published"],
            55.0)

    def test_published_thin_beside_legacy_high_still_fails(self):
        rows = [row(data_score_published=35.0,
                    story_data_100=35.0, data_score=65.0,
                    verdict_data_score=65.0)]
        result = verifier.verify_board(
            rows, arbiter_record=record(rows),
            slips={"categories": {}})
        self.assertIn("thin_truth_mismatch", codes(result))


class BookedLegIdentity(unittest.TestCase):
    def alt_leg(self, r):
        return leg(
            r, market="2nd Half - Total", specifier="total=0.5",
            outcome="Over 0.5", odds=1.18, confidence=78.8,
            is_alt=True,
            alt_reason="family best line for second_half_goals",
            sourced_from="family_best_line:second_half_goals",
            board_pick={"market": "Away O/U",
                        "specifier": "total=1.5",
                        "outcome": "Over 1.5", "odds": 1.81},
            slip_leg={"market": "2nd Half - Total",
                      "specifier": "total=0.5",
                      "outcome": "Over 0.5", "odds": 1.18})

    def test_alternative_leg_with_proof_passes(self):
        rows = [row()]
        slips = {"categories": {
            "halves_10": {"legs": [self.alt_leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("booked_leg_odds_mismatch",
                         codes(result))
        self.assertNotIn("booked_leg_alt_proof_missing",
                         codes(result))

    def test_tier1_alternative_leg_passes(self):
        rows = [row()]
        three = leg(rows[0], market="Over/Under",
                    specifier="total=1.5", outcome="Over 1.5",
                    odds=1.21, confidence=84.9,
                    sourced_from="tier1_calibrated_pool")
        slips = {"categories": {"three_odds": {"legs": [three]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("booked_leg_odds_mismatch",
                         codes(result))
        self.assertNotIn("booked_leg_alt_proof_missing",
                         codes(result))

    def test_alternative_leg_without_proof_fails(self):
        rows = [row()]
        bare = leg(rows[0], market="2nd Half - Total",
                   specifier="total=0.5", outcome="Over 0.5",
                   odds=1.18)
        slips = {"categories": {"halves_10": {"legs": [bare]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def test_same_leg_moved_odds_still_fails(self):
        rows = [row()]
        moved = leg(rows[0], odds=1.65)
        slips = {"categories": {"steady_5": {"legs": [moved]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_odds_mismatch", codes(result))

    def test_alternative_leg_on_steady_5_without_source_fails(self):
        # A self stamped alternative leg on a clean category,
        # with no family source stamp and confidence one, is
        # not family proof. Steady 5 books the final leg only.
        rows = [row()]
        forged = self.alt_leg(rows[0])
        forged["confidence"] = 1.0
        del forged["sourced_from"]
        slips = {"categories": {"steady_5": {"legs": [forged]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def test_alternative_leg_without_family_source_fails(self):
        rows = [row()]
        forged = self.alt_leg(rows[0])
        del forged["sourced_from"]
        slips = {"categories": {"halves_10": {"legs": [forged]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def test_alternative_leg_slip_leg_odds_mismatch_fails(self):
        rows = [row()]
        forged = self.alt_leg(rows[0])
        forged["slip_leg"] = dict(forged["slip_leg"], odds=9.99)
        slips = {"categories": {"halves_10": {"legs": [forged]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def test_alternative_leg_confidence_out_of_range_fails(self):
        for confidence in (-1.0, 101.0):
            rows = [row()]
            forged = self.alt_leg(rows[0])
            forged["confidence"] = confidence
            slips = {"categories": {
                "halves_10": {"legs": [forged]}}}
            result = verifier.verify_board(
                rows, arbiter_record=record(rows), slips=slips)
            self.assertIn("booked_leg_alt_proof_missing",
                          codes(result), confidence)

    def test_tier1_corners_leg_fails(self):
        # The Tier 1 proof is the full triple: the Over/Under
        # market, the total 1.5 specifier and the Over 1.5
        # outcome. A corners leg at total 9.5 that happens to
        # carry an Over 1.5 outcome is not that proof.
        rows = [row()]
        corners = leg(rows[0], market="Total Corners",
                      specifier="total=9.5", outcome="Over 1.5",
                      odds=1.21, confidence=84.9,
                      sourced_from="tier1_calibrated_pool")
        slips = {"categories": {"three_odds": {"legs": [corners]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def test_tier1_wrong_total_fails(self):
        rows = [row()]
        wrong = leg(rows[0], market="Over/Under",
                    specifier="total=2.5", outcome="Over 1.5",
                    odds=1.21, confidence=84.9,
                    sourced_from="tier1_calibrated_pool")
        slips = {"categories": {"three_odds": {"legs": [wrong]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))

    def safety_leg(self, r, **over):
        # A labelled Lottery booking safety leg that also
        # passes the shared admission fence: confidence
        # seventy beside implied sixty five, and a lower
        # bound expected value of minus ten percent.
        base = {"confidence": 70.0, "implied_prob": 65.0,
                "lb_ev": -0.10,
                "speculative_labels": ["booking_safety_only"]}
        base.update(over)
        return leg(r, **base)

    def test_lottery_booking_safety_label_passes(self):
        rows = [row(slip_eligible=False)]
        slips = {"categories": {
            "lottery_ticket": {"legs": [self.safety_leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("booked_leg_not_eligible",
                         codes(result))

    def test_lottery_safety_coherence_gap_fails(self):
        # Confidence 96.5 beside implied 64.66 is a gap of
        # more than twenty five points. The label alone must
        # not carry it onto the ticket.
        rows = [row(slip_eligible=False, confidence=96.5)]
        safety = self.safety_leg(rows[0], confidence=96.5,
                                 implied_prob=64.66)
        slips = {"categories": {
            "lottery_ticket": {"legs": [safety]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("coherence_quarantine", detail)
        self.assertNotIn("..", detail)

    def test_lottery_safety_confidence_below_fifty_fails(self):
        rows = [row(slip_eligible=False, confidence=49.9)]
        safety = self.safety_leg(rows[0], confidence=49.9,
                                 implied_prob=50.0)
        slips = {"categories": {
            "lottery_ticket": {"legs": [safety]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))

    def test_lottery_safety_missing_proof_fails_closed(self):
        # No implied probability and no lower bound recorded:
        # the allowance fails closed instead of trusting the
        # label.
        rows = [row(slip_eligible=False)]
        safety = leg(rows[0],
                     speculative_labels=["booking_safety_only"])
        slips = {"categories": {
            "lottery_ticket": {"legs": [safety]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))

    def test_unlabelled_ineligible_lottery_leg_fails(self):
        rows = [row(slip_eligible=False)]
        slips = {"categories": {
            "lottery_ticket": {"legs": [leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))

    def test_labelled_safety_leg_on_clean_slip_fails(self):
        rows = [row(slip_eligible=False)]
        safety = leg(rows[0],
                     speculative_labels=["booking_safety_only"])
        slips = {"categories": {"steady_5": {"legs": [safety]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))

    def forged_result(self, row_over, leg_over, drop_row=()):
        # One same identity labelled Lottery leg carrying good
        # claim fields beside a board row carrying the true
        # claim fields. The row fields must win, so the leg
        # cannot overwrite a contradicting row into a pass.
        rows = [row(slip_eligible=False, **row_over)]
        for key in drop_row:
            del rows[0][key]
        safety = self.safety_leg(rows[0], **leg_over)
        slips = {"categories": {
            "lottery_ticket": {"legs": [safety]}}}
        return verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)

    def assert_lottery_confidence_fence(self, result):
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("shared Lottery admission fence", detail)
        self.assertIn("lottery_confidence_below_50", detail)

    def test_lottery_forged_leg_coherence_gap_fails(self):
        result = self.forged_result(
            {"confidence": 96.5, "implied_prob": 64.66,
             "lb_ev": -0.10},
            {"confidence": 70.0, "implied_prob": 65.0})
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("coherence_quarantine", detail)
        self.assertNotIn("..", detail)

    def test_lottery_forged_leg_confidence_below_fifty_fails(self):
        result = self.forged_result(
            {"confidence": 49.9, "implied_prob": 50.0,
             "lb_ev": -0.10},
            {"confidence": 70.0, "implied_prob": 65.0})
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("lottery_confidence_below_50", detail)

    def test_lottery_row_calibrated_only_below_fifty_fails(self):
        # The row carries only the calibrated field at 49.9.
        # The leg copy at seventy must not stand beside it.
        result = self.forged_result(
            {"confidence_calibrated": 49.9},
            {"confidence": 70.0},
            drop_row=("confidence",))
        self.assert_lottery_confidence_fence(result)

    def test_lottery_row_confidence_beside_low_c_hat_fails(self):
        # Confidence and its calibrated twin are one claim.
        # The lowest row field present is judged, so seventy
        # beside 49.9 fails closed.
        result = self.forged_result(
            {"confidence": 70.0, "c_hat": 49.9},
            {"confidence": 70.0})
        self.assert_lottery_confidence_fence(result)

    def test_lottery_row_confidence_beside_low_calibrated_fails(self):
        result = self.forged_result(
            {"confidence": 70.0,
             "confidence_calibrated": 49.9},
            {"confidence": 70.0})
        self.assert_lottery_confidence_fence(result)

    def test_lottery_row_fraction_beside_percent_fails(self):
        # The shared convention reads a value at or below one
        # as a fraction and a value above one as a percent.
        # Each shape below is a true claim below fifty hiding
        # behind scale beside a percent scale field at
        # seventy: 0.499 is 49.9 percent, 0.70 is seventy
        # percent beside 49.9 percent, and 0.005 is one half
        # of one percent, never fifty percent.
        shapes = (
            {"confidence": 70.0, "c_hat": 0.499},
            {"confidence": 0.70,
             "confidence_calibrated": 49.9},
            {"confidence": 70.0, "c_hat": 0.005},
        )
        for row_over in shapes:
            with self.subTest(row_over=row_over):
                result = self.forged_result(
                    row_over, {"confidence": 70.0})
                self.assert_lottery_confidence_fence(result)

    def test_lottery_row_c_hat_only_below_fifty_still_fails(self):
        result = self.forged_result(
            {"c_hat": 49.9},
            {"confidence": 70.0},
            drop_row=("confidence",))
        self.assert_lottery_confidence_fence(result)

    def test_lottery_row_all_confidence_fields_above_fifty_passes(self):
        # Every row confidence field present sits at or above
        # fifty, on mixed scales, beside a lawful leg. The
        # fraction field reads as sixty eight percent beside
        # seventy and sixty six percent, so the leg passes.
        result = self.forged_result(
            {"confidence": 70.0, "c_hat": 0.68,
             "confidence_calibrated": 66.0,
             "implied_prob": 65.0, "lb_ev": -0.10},
            {"confidence": 70.0})
        self.assertNotIn("booked_leg_not_eligible",
                         codes(result))

    def test_lottery_row_calibrated_only_above_fifty_passes(self):
        # The row carries only the calibrated field, at
        # seventy. That one field is the claim and it clears
        # the fence beside a lawful leg.
        result = self.forged_result(
            {"confidence_calibrated": 70.0},
            {"confidence": 70.0},
            drop_row=("confidence",))
        self.assertNotIn("booked_leg_not_eligible",
                         codes(result))

    def test_lottery_forged_leg_lower_bound_fails(self):
        result = self.forged_result(
            {"confidence": 70.0, "implied_prob": 65.0,
             "lb_ev": -0.50},
            {"lb_ev": -0.10})
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("lottery_lb_ev_below_floor", detail)

    def test_lottery_forged_leg_edge_suppression_cleared_fails(self):
        result = self.forged_result(
            {"confidence": 70.0, "implied_prob": 65.0,
             "lb_ev": -0.10, "edge_suppressed": True},
            {"edge_suppressed": False})
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("edge_suppressed", detail)

    def test_lottery_forged_leg_evidence_cleared_fails(self):
        result = self.forged_result(
            {"confidence": 70.0, "implied_prob": 65.0,
             "lb_ev": -0.10,
             "evidence_verdict": "NOT_SUPPORTED"},
            {"evidence_verdict": "SUPPORTED"})
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("audit_not_supported", detail)

    def test_lottery_row_missing_implied_leg_supplies_passes(self):
        # The lawful supply case: the row carries no implied
        # probability, so the leg supplies that one field and
        # the labelled leg passes the admission fence.
        rows = [row(slip_eligible=False, confidence=70.0,
                    lb_ev=-0.10)]
        self.assertNotIn("implied_prob", rows[0])
        slips = {"categories": {
            "lottery_ticket": {"legs": [self.safety_leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("booked_leg_not_eligible",
                         codes(result))

    def test_eligible_labelled_lottery_leg_failing_admission_fails(self):
        # An eligible stamp never exempts a labelled leg from
        # the admission fence. Odds of 1.02 sit outside the
        # Lottery band of 1.10 to 2.50, so the board withholds
        # until the builder removes the leg.
        rows = [row(slip_eligible=True, odds=1.02,
                    confidence=70.0, implied_prob=65.0,
                    lb_ev=-0.10)]
        slips = {"categories": {
            "lottery_ticket": {"legs": [self.safety_leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_not_eligible", codes(result))
        detail = [f["detail"] for f in result["failures"]
                  if f["code"] == "booked_leg_not_eligible"][0]
        self.assertIn("lottery_odds_out_of_band", detail)
        self.assertNotIn("..", detail)

    def test_alternative_leg_empty_family_name_fails(self):
        for sourced_from in ("family_best_line:",
                             "family_best_line:   "):
            rows = [row()]
            forged = self.alt_leg(rows[0])
            forged["sourced_from"] = sourced_from
            slips = {"categories": {
                "halves_10": {"legs": [forged]}}}
            result = verifier.verify_board(
                rows, arbiter_record=record(rows), slips=slips)
            self.assertIn("booked_leg_alt_proof_missing",
                          codes(result), sourced_from)

    def test_alternative_leg_zero_confidence_fails(self):
        rows = [row()]
        forged = self.alt_leg(rows[0])
        forged["confidence"] = 0.0
        slips = {"categories": {"halves_10": {"legs": [forged]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("booked_leg_alt_proof_missing",
                      codes(result))


class RepetitionScope(unittest.TestCase):
    def test_overlap_exempt_set_is_shared_definition(self):
        # One definition, imported, so the verifier scope can
        # never drift from the empty majority gate scope.
        import empty_majority_gate
        self.assertIs(verifier.OVERLAP_EXEMPT_CATEGORIES,
                      empty_majority_gate.OVERLAP_EXEMPT_CATEGORIES)


    def test_exempt_categories_do_not_collapse_ratio(self):
        rows = [row(i) for i in range(12)]
        core = [leg(r) for r in rows[:5]]
        exempt = [leg(rows[i % 5]) for i in range(20)]
        slips = {"categories": {
            "steady_5": {"legs": core},
            "halves_10": {"legs": exempt[:10]},
            "lottery_ticket": {"legs": exempt[10:]},
        }}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("slip_repetition_collapsed",
                         codes(result))
        self.assertEqual(result["counts"]["booked_entries"], 25)
        self.assertLessEqual(
            result["counts"]["repetition_ratio"], 2.0)

    def test_core_repetition_above_ceiling_warns_only(self):
        # Test-change-reason: Peter ruling at 04:30 Nigerian
        # time on 25 December 2026, approved narrowly. The
        # Arbiter verifier repetition ceiling is a printed
        # warning, never a withheld board by itself. This
        # board covers five unique fixtures from twelve
        # eligible selections, so coverage does not collapse,
        # and the two leg sets differ, so no identical leg
        # set failure stands either. Twelve entries over
        # five unique fixtures is a ratio of 2.40, above the
        # 2.00 warning ceiling. Test-change-reason: lane 616
        # commit 4 exact gate, 25 Dec 2026. The seven signed
        # finals outside the scoped core slips reach Singles
        # Basket separate one-leg codes, which repetition
        # scope already exempts, so the warning counts stand
        # and no exact final is silently dropped.
        rows = [row(i) for i in range(12)]
        slips = {"categories": {
            "steady_5": {"legs": [leg(rows[i]) for i in
                                  (0, 1, 2, 3, 4, 0, 1)]},
            "banker_treble": {"legs": [leg(rows[i]) for i in
                                       (0, 1, 2, 3, 4)]},
            "singles_basket": {"legs": [leg(r)
                                        for r in rows[5:]]},
        }}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertNotIn("slip_repetition_collapsed",
                         codes(result))
        self.assertNotIn("slip_coverage_collapsed",
                         codes(result))
        self.assertNotIn("identical_leg_sets_named_differently",
                         codes(result))
        warnings = [w for w in result["warnings"]
                    if w["code"] == "slip_repetition_high"]
        self.assertEqual(len(warnings), 1, result["warnings"])
        self.assertIn("12 entries over 5 unique fixtures",
                      warnings[0]["detail"])
        self.assertIn("repetition ratio of 2.40",
                      warnings[0]["detail"])
        self.assertIn("never withholds the board by itself",
                      warnings[0]["detail"])
        self.assertEqual(result["counts"]["repetition_entries"],
                         12)
        self.assertEqual(result["counts"]["repetition_unique"],
                         5)
        self.assertTrue(result["ok"], result["failures"])
        self.assertFalse(result["withheld"])
        self.assertTrue(result["booking_allowed"])

    def test_coverage_and_identical_sets_still_fail_hard(self):
        # The same narrow ruling keeps the hard failures. A
        # board with twelve entries over only three unique
        # fixtures from twelve eligible selections has
        # collapsed coverage, and the two categories carry
        # identical leg sets. Both still withhold. The
        # repetition itself is named only as the printed
        # warning, with its counts stated plainly.
        rows = [row(i) for i in range(12)]
        repeated = [leg(rows[i % 3]) for i in range(12)]
        slips = {"categories": {
            "steady_5": {"legs": repeated[:6]},
            "banker_treble": {"legs": repeated[6:]},
        }}
        result = verifier.verify_board(
            rows, arbiter_record=record(rows), slips=slips)
        self.assertIn("slip_coverage_collapsed", codes(result))
        self.assertIn("identical_leg_sets_named_differently",
                      codes(result))
        self.assertNotIn("slip_repetition_collapsed",
                         codes(result))
        warnings = [w for w in result["warnings"]
                    if w["code"] == "slip_repetition_high"]
        self.assertEqual(len(warnings), 1, result["warnings"])
        self.assertIn("12 entries over 3 unique fixtures",
                      warnings[0]["detail"])
        self.assertIn("repetition ratio of 4.00",
                      warnings[0]["detail"])
        self.assertTrue(result["withheld"])
        self.assertFalse(result["booking_allowed"])


def producer_result(final_over=None):
    final = {"event_id": "sr:match:0", "market": "Away O/U",
             "specifier": "total=1.5", "outcome": "Over 1.5",
             "odds": 1.81, "probability": 0.70,
             "chosen_engine": "goat", "agreement": True,
             "thin_data": False, "data_tier": "full"}
    final.update(final_over or {})
    card = {"leg": {"market": "Away O/U",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"}, "core": {}}
    return {"fixtures": [{
        "event_id": "sr:match:0", "final_pick": final,
        "record": {"slip_eligible": True, "path": "agreement",
                   "reason": "agree", "gate_failures": {}},
        "goat_card": dict(card), "oracle_card": dict(card),
        "presentation": None}]}


class ProducerStamps(unittest.TestCase):
    def test_no_bet_missing_eligibility_key_is_stamped(self):
        r = row(verdict="NO_BET", market=None, specifier=None,
                outcome=None, odds=None,
                no_bet_reason="thin nonsenior fixture",
                no_bet_reason_code="nonsenior_thin")
        del r["slip_eligible"]
        applied = producer.apply_to_verdicts(
            producer_result(), [r], now=NOW)[0]
        self.assertIn("slip_eligible", applied)
        # Derived in one place for selection and No bet rows:
        # not eligible, never undecided (Jordan against
        # Lebanon, 30 Dec 2026).
        self.assertIs(applied["slip_eligible"], False)
        result = verifier.verify_board(
            [applied],
            arbiter_record=record([row()]),
            slips={"categories": {}})
        self.assertNotIn("eligibility_unstamped", codes(result))

    def test_stale_thin_tier_restamped_from_thin_truth(self):
        # Kicked off row with no Arbiter final, as tonight.
        r = row(verdict="NO_BET", market=None, specifier=None,
                outcome=None, odds=None, data_tier="thin",
                eventId="sr:match:kicked-off",
                slip_eligible=None,
                no_bet_reason="no markets",
                no_bet_reason_code="no_markets")
        applied = producer.apply_to_verdicts(
            producer_result(), [r], now=NOW)[0]
        self.assertIs(applied["thin_data"], False)
        self.assertEqual(applied["data_tier"], "full")

    def test_tier_restamp_keeps_tier_without_basis(self):
        # No score and no story basis on the row: the tier is
        # the only evidence left, so the restamp must not
        # erase it to match a bare thin stamp.
        r = row(verdict="NO_BET", market=None, specifier=None,
                outcome=None, odds=None, data_tier="thin",
                thin_data=False,
                eventId="sr:match:kicked-off",
                slip_eligible=None,
                no_bet_reason="no markets",
                no_bet_reason_code="no_markets")
        for key in ("data_score_published", "story_data_100",
                    "verdict_data_score", "story_thin_data"):
            del r[key]
        applied = producer.apply_to_verdicts(
            producer_result(), [r], now=NOW)[0]
        self.assertEqual(applied["data_tier"], "thin")
        self.assertIs(applied["thin_data"], False)

    def test_repository_projection_carries_leg_proof(self):
        applied = [row()]
        built_leg = dict(
            applied[0], eventId="sr:match:0",
            market="2nd Half - Total", specifier="total=0.5",
            outcome="Over 0.5", odds=1.18, confidence=78.8,
            is_alt=True, alt_reason="family best line",
            sourced_from="family_best_line:second_half_goals",
            board_pick={"market": "Away O/U",
                        "specifier": "total=1.5",
                        "outcome": "Over 1.5", "odds": 1.81},
            slip_leg={"market": "2nd Half - Total",
                      "specifier": "total=0.5",
                      "outcome": "Over 0.5", "odds": 1.18},
            speculative_labels=["booking_safety_only"],
            lottery_booking_safety_only=True)
        import slip_builder
        original = slip_builder.build_slips
        slip_builder.build_slips = lambda *a, **k: {
            "halves_10": {"legs": [built_leg],
                          "empty_reason": None, "notes": []}}
        try:
            slips = producer.repository_slips(
                {}, applied, NOW)
        finally:
            slip_builder.build_slips = original
        projected = slips["categories"]["halves_10"]["legs"][0]
        self.assertTrue(projected["is_alt"])
        self.assertEqual(projected["alt_reason"],
                         "family best line")
        self.assertEqual(projected["speculative_labels"],
                         ["booking_safety_only"])
        self.assertEqual(projected["confidence"], 78.8)
        result = verifier.verify_board(
            applied, arbiter_record=record(applied),
            slips=slips)
        self.assertNotIn("booked_leg_odds_mismatch",
                         codes(result))
        self.assertNotIn("booked_leg_alt_proof_missing",
                         codes(result))


if __name__ == "__main__":
    unittest.main()
