"""Held synthetic present-class judge census tests, lane767.

No live model, no transport, no credential. Synthetic stamps only.
A coherent stamp is shape, not proof a model ran; these tests prove
census arithmetic and classification, never invocation.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core as arb

CONFLICT = "conflicting_or_unverifiable_evidence"


def judge_row(event, triggers, verdict="A_stands"):
    return {
        "event_id": event, "decision_cohort": "judge",
        "judge_route": "gemini_testing",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "gemini-3.5-flash", "judge_degraded": False,
        "judge_error_kind": None, "judge_fallback_cause": None,
        "judge_triggers": list(triggers),
        "model_fact_check_ran": True, "judge_model_attempted": True,
        "judge_model_response_received": True,
        "judge_model_decided": True, "judge_verdict": verdict}


def fallback_row(event, triggers, verdict="A_stands"):
    return {
        "event_id": event,
        "decision_cohort": "deterministic_fallback_degraded",
        "judge_route": "deterministic_fallback",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "deterministic-evidence-checker-v1",
        "judge_degraded": True, "judge_error_kind": "unavailable",
        "judge_fallback_cause": "unavailable",
        "judge_triggers": list(triggers),
        "model_fact_check_ran": False, "judge_model_attempted": False,
        "judge_model_response_received": False,
        "judge_model_decided": False, "judge_verdict": verdict}


def frozen_rows():
    """Frozen 25 December shape: 29 routed, all degraded.

    Class counts conflict 29, disagreement 19, no_bet_vs_pick 10,
    low_margin 8, odds_anomaly 1, audit absent. Verdicts A 12,
    B 11, abstain 6. Set sizes: one fixture carries four classes,
    seven carry three, twenty-one carry two.
    """
    rows = []
    # 1 x four classes: odds, disagreement, low margin, conflict.
    rows.append(["odds_anomaly", "disagreement", "low_margin",
                 CONFLICT])
    # 7 x three classes.
    for _ in range(4):
        rows.append(["disagreement", "low_margin", CONFLICT])
    for _ in range(3):
        rows.append(["disagreement", "no_bet_vs_pick", CONFLICT])
    # 21 x two classes: disagreement 11 more, no_bet 7, low 3.
    for _ in range(11):
        rows.append(["disagreement", CONFLICT])
    for _ in range(7):
        rows.append(["no_bet_vs_pick", CONFLICT])
    for _ in range(3):
        rows.append(["low_margin", CONFLICT])
    verdicts = (["A_stands"] * 12 + ["B_stands"] * 11
                + ["abstain"] * 6)
    assert len(rows) == 29 and len(verdicts) == 29
    return [fallback_row("sr:frozen-%02d" % index, triggers, verdict)
            for index, (triggers, verdict)
            in enumerate(zip(rows, verdicts))]


class FrozenShapeTests(unittest.TestCase):
    def test_frozen_counts_recompute(self):
        census = arb.present_class_census(frozen_rows())
        self.assertEqual(census["routed"], 29)
        self.assertEqual(census["model_decided"], 0)
        self.assertEqual(census["degraded"], 29)
        self.assertEqual(census["unknown"], 0)
        self.assertEqual(census["verdicts"], {
            "A_stands": 12, "B_stands": 11, "abstain": 6,
            "other_or_missing": 0})
        self.assertEqual(census["agreements"], 0)
        self.assertEqual(census["audit_due"], 0)
        self.assertEqual(census["audit_denominator"], 0)
        self.assertIsNone(census["audit_rate"])
        present = {name: row["present"]
                   for name, row in census["classes"].items()}
        self.assertEqual(present, {
            "disagreement": 19, "low_margin": 8,
            "no_bet_vs_pick": 10, CONFLICT: 29,
            "odds_anomaly": 1, "agreement_audit_sample": 0})
        self.assertEqual(census["absent_classes"],
                         ["agreement_audit_sample"])
        self.assertEqual(census["conflict_alone_fixtures"], 0)
        self.assertFalse(census["present_class_proof_met"])
        self.assertFalse(census["minimum_three_met"])
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        # Every present non-audit class uncovered: wider than the
        # audit-absence gap, so no audit ruling could cover it.
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertEqual(
            set(census["uncovered_present_classes"]),
            {"disagreement", "low_margin", "no_bet_vs_pick",
             CONFLICT, "odds_anomaly"})


class PresentProofTests(unittest.TestCase):
    def decided_rows(self):
        # Four primaries in the lane762 shape, conflict secondary
        # on each. Synthetic events, not the frozen identities.
        return [
            judge_row("sr:p-odds",
                      ["odds_anomaly", "disagreement", "low_margin",
                       CONFLICT]),
            judge_row("sr:p-nobet", ["no_bet_vs_pick", CONFLICT],
                      "B_stands"),
            judge_row("sr:p-margin",
                      ["low_margin", "disagreement", CONFLICT]),
            judge_row("sr:p-disagree", ["disagreement", CONFLICT],
                      "B_stands"),
        ]

    def test_each_present_class_decided_minimum_three(self):
        census = arb.present_class_census(self.decided_rows())
        self.assertTrue(census["present_class_proof_met"])
        self.assertTrue(census["minimum_three_met"])
        self.assertEqual(census["distinct_decided_fixtures"], 4)
        self.assertEqual(census["uncovered_present_classes"], [])
        for name in census["present_classes"]:
            self.assertGreaterEqual(
                census["classes"][name]["decided"], 1, name)
        self.assertIn("sr:p-odds",
                      census["classes"]["odds_anomaly"]
                      ["decided_event_ids"])
        # Audit absent and everything else covered: the only
        # ruling-coverable gap, classification only, no ruling
        # invented by the census.
        self.assertEqual(census["gap_class"], "audit_absence_only")
        self.assertTrue(census["ruling_coverable"])

    def test_overlap_below_minimum_three_is_wider(self):
        rows = [judge_row("sr:only-1",
                          ["odds_anomaly", "disagreement",
                           "low_margin", "no_bet_vs_pick", CONFLICT]),
                judge_row("sr:only-2", ["disagreement", CONFLICT])]
        census = arb.present_class_census(rows)
        self.assertEqual(census["uncovered_present_classes"], [])
        self.assertFalse(census["minimum_three_met"])
        self.assertFalse(census["present_class_proof_met"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertIn("minimum_three_distinct_decided",
                      census["uncovered_names"])

    def test_abstain_and_degraded_never_decided(self):
        rows = self.decided_rows()
        rows[0] = judge_row(
            "sr:p-odds",
            ["odds_anomaly", "disagreement", "low_margin", CONFLICT],
            verdict="abstain")
        rows.append(fallback_row("sr:deg", ["odds_anomaly", CONFLICT]))
        census = arb.present_class_census(rows)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["decided"], 0)
        self.assertIn("odds_anomaly",
                      census["uncovered_present_classes"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertIn("not judge approval",
                      census["degraded_wording"])

    def test_audit_present_uncovered_is_not_ruling_coverable(self):
        rows = self.decided_rows()
        audit = judge_row("sr:audit", ["agreement_audit_sample"])
        audit.update(agreement_case=True, strong_agreement=True,
                     agreement_audit_due=True,
                     decision_cohort="deterministic_fallback_degraded",
                     judge_route="deterministic_fallback",
                     judge_model="deterministic-evidence-checker-v1",
                     judge_degraded=True,
                     judge_error_kind="unavailable",
                     judge_fallback_cause="unavailable",
                     model_fact_check_ran=False,
                     judge_model_attempted=False,
                     judge_model_response_received=False,
                     judge_model_decided=False)
        census = arb.present_class_census(rows + [audit])
        self.assertTrue(census["audit_present"])
        self.assertFalse(census["audit_covered"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertIn("agreement_audit_sample",
                      census["uncovered_names"])

    def test_audit_covered_gap_none(self):
        rows = self.decided_rows()
        audit = judge_row("sr:audit", ["agreement_audit_sample"])
        audit.update(agreement_case=True, strong_agreement=True,
                     agreement_audit_due=True)
        census = arb.present_class_census(rows + [audit])
        self.assertTrue(census["audit_covered"])
        self.assertEqual(census["audit_denominator"], 1)
        self.assertEqual(census["audit_rate"], 1.0)
        self.assertEqual(census["gap_class"], "none_audit_covered")
        self.assertFalse(census["ruling_coverable"])

    def test_unknown_and_conflict_alone_named(self):
        rows = self.decided_rows()
        rows.append({"event_id": "sr:bad",
                     "decision_cohort": "judge",
                     "judge_triggers": ["disagreement"]})
        rows.append(fallback_row("sr:alone", [CONFLICT]))
        census = arb.present_class_census(rows)
        self.assertEqual(census["unknown"], 1)
        self.assertEqual(census["conflict_alone_fixtures"], 1)
        # The unknown row inflates no class count.
        self.assertEqual(
            census["classes"]["disagreement"]["present"], 3)
        self.assertTrue(census["stamp_shape_only"])


if __name__ == "__main__":
    unittest.main()
