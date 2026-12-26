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


def decided_rows():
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


def producer_fault_row(event="sr:producer-fault"):
    return {
        "event_id": event, "producer_fault": True,
        "decision_cohort": "producer_fault",
        "judge_route": "none_producer_fault",
        "judge_route_attempted": None, "judge_provider": None,
        "judge_model": None, "judge_degraded": False,
        "judge_error_kind": None, "judge_fallback_cause": None,
        "judge_triggers": [], "model_fact_check_ran": False,
        "judge_model_attempted": False,
        "judge_model_response_received": False,
        "judge_model_decided": False, "judge_verdict": None}


def no_trigger_row(event="sr:no-trigger"):
    return {
        "event_id": event, "decision_cohort": "no_trigger",
        "judge_route": "deterministic_fast_path",
        "judge_route_attempted": None, "judge_provider": None,
        "judge_model": "deterministic-evidence-checker-v1",
        "judge_degraded": False, "judge_error_kind": None,
        "judge_fallback_cause": None, "judge_triggers": [],
        "model_fact_check_ran": False,
        "judge_model_attempted": False,
        "judge_model_response_received": False,
        "judge_model_decided": False, "judge_verdict": None}


def audit_decided_row(event):
    row = judge_row(event, ["agreement_audit_sample"])
    row.update(agreement_case=True, strong_agreement=True,
               agreement_audit_due=True)
    return row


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
        self.assertEqual(census["cohort_unknown"], 0)
        self.assertEqual(census["identity_unknown_rows"], 0)
        self.assertEqual(census["duplicate_event_rows"], 0)
        self.assertEqual(census["duplicate_event_ids"], [])
        self.assertEqual(census["invalid_event_id_rows"], 0)
        self.assertEqual(census["audit_proof_state"], "absent")
        self.assertFalse(census["non_audit_coverage_vacuous"])
        self.assertEqual(census["caller_record_scope_required"],
                         "every_board_record")
        self.assertFalse(census["non_audit_present_class_proof_met"])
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
        self.assertTrue(census["non_audit_present_class_proof_met"])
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
        self.assertEqual(census["unknown"], 0)
        self.assertEqual(census["producer_fault"], 0)
        self.assertEqual(census["audit_proof_state"], "absent")
        self.assertFalse(census["non_audit_coverage_vacuous"])

    def test_overlap_below_minimum_three_is_wider(self):
        rows = [judge_row("sr:only-1",
                          ["odds_anomaly", "disagreement",
                           "low_margin", "no_bet_vs_pick", CONFLICT]),
                judge_row("sr:only-2", ["disagreement", CONFLICT])]
        census = arb.present_class_census(rows)
        self.assertEqual(census["uncovered_present_classes"], [])
        self.assertFalse(census["minimum_three_met"])
        self.assertFalse(census["non_audit_present_class_proof_met"])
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
        # The renamed field covers non-audit classes only. Audit
        # present and uncovered still makes the whole gap wider.
        self.assertTrue(
            census["non_audit_present_class_proof_met"])
        self.assertEqual(census["audit_proof_state"],
                         "present_uncovered")
        self.assertFalse(census["non_audit_coverage_vacuous"])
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
        self.assertEqual(census["audit_proof_state"],
                         "present_covered")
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
        self.assertEqual(census["cohort_unknown"], 1)
        self.assertEqual(census["identity_unknown_rows"], 0)
        self.assertEqual(census["conflict_alone_fixtures"], 1)
        # The unknown row inflates no class count, and it blocks
        # proof even though every coherent present class is
        # covered by the primaries.
        self.assertEqual(
            census["classes"]["disagreement"]["present"], 3)
        self.assertFalse(
            census["non_audit_present_class_proof_met"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertIn("unknown_rows_present",
                      census["uncovered_names"])
        self.assertTrue(census["stamp_shape_only"])


class UnknownAndIdentityGateTests(unittest.TestCase):
    def assert_blocked(self, census, name):
        self.assertFalse(
            census["non_audit_present_class_proof_met"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertIn(name, census["uncovered_names"])

    def test_unknown_only_odds_class_blocks_proof(self):
        rows = decided_rows()[1:]
        rows.append({"event_id": "sr:bad-odds",
                     "decision_cohort": "judge",
                     "judge_triggers": ["odds_anomaly"]})
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed"], 3)
        self.assertEqual(census["unknown"], 1)
        self.assertEqual(census["cohort_unknown"], 1)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["present"], 0)
        self.assertIn("odds_anomaly", census["absent_classes"])
        self.assertEqual(census["distinct_decided_fixtures"], 3)
        self.assert_blocked(census, "unknown_rows_present")

    def test_incoherent_degraded_odds_row_blocks_proof(self):
        rows = decided_rows()[1:]
        bad = judge_row("sr:bad-degraded", ["odds_anomaly"])
        bad.update(judge_degraded=True,
                   judge_error_kind="unavailable",
                   judge_fallback_cause="unavailable")
        census = arb.present_class_census(rows + [bad])
        self.assertEqual(census["unknown"], 1)
        self.assertEqual(census["cohort_unknown"], 1)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["present"], 0)
        self.assert_blocked(census, "unknown_rows_present")

    def test_unknown_trigger_beside_primaries_blocks_proof(self):
        rows = decided_rows()
        rows.append(judge_row("sr:unknown-trigger",
                              ["mystery_trigger"]))
        census = arb.present_class_census(rows)
        self.assertEqual(census["unknown"], 1)
        self.assertEqual(census["distinct_decided_fixtures"], 4)
        self.assert_blocked(census, "unknown_rows_present")

    def test_producer_fault_blocks_proof_and_ruling(self):
        census = arb.present_class_census(
            decided_rows() + [producer_fault_row()])
        self.assertEqual(census["unknown"], 0)
        self.assertEqual(census["producer_fault"], 1)
        self.assertEqual(census["distinct_decided_fixtures"], 4)
        self.assert_blocked(
            census, "producer_fault_rows_present")

    def test_duplicate_event_split_classes_cannot_cover_both(self):
        rows = [
            judge_row("sr:dup", ["odds_anomaly", CONFLICT]),
            judge_row("sr:dup", ["no_bet_vs_pick", CONFLICT]),
            judge_row("sr:margin",
                      ["low_margin", "disagreement", CONFLICT]),
            judge_row("sr:disagree", ["disagreement", CONFLICT]),
        ]
        census = arb.present_class_census(rows)
        self.assertEqual(census["records"], 4)
        self.assertEqual(census["routed"], 4)
        self.assertEqual(census["routed_identity_valid"], 2)
        self.assertEqual(census["unknown"], 2)
        self.assertEqual(census["cohort_unknown"], 0)
        self.assertEqual(census["identity_unknown_rows"], 2)
        self.assertEqual(census["duplicate_event_rows"], 2)
        self.assertEqual(census["duplicate_event_ids"], ["sr:dup"])
        self.assertEqual(census["invalid_event_id_rows"], 0)
        # Present classes still name what the coherent routed
        # rows carried, deduped by event where identity is a
        # string. Decided coverage excludes both duplicate rows.
        self.assertEqual(
            census["classes"]["odds_anomaly"]["present"], 1)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["decided"], 0)
        self.assertEqual(
            census["classes"]["no_bet_vs_pick"]["present"], 1)
        self.assertEqual(
            census["classes"]["no_bet_vs_pick"]["decided"], 0)
        self.assertEqual(census["classes"][CONFLICT]["present"], 3)
        self.assertEqual(census["classes"][CONFLICT]["decided"], 2)
        self.assertEqual(
            census["classes"][CONFLICT]["decided_event_ids"],
            ["sr:disagree", "sr:margin"])
        self.assertEqual(census["model_decided"], 2)
        self.assertEqual(census["distinct_decided_fixtures"], 2)
        self.assertIn("odds_anomaly",
                      census["uncovered_present_classes"])
        self.assertIn("no_bet_vs_pick",
                      census["uncovered_present_classes"])
        self.assert_blocked(
            census, "duplicate_event_rows_present")
        self.assertIn("unknown_rows_present",
                      census["uncovered_names"])

    def test_duplicate_same_event_same_class_does_not_inflate(self):
        rows = [judge_row("sr:same", ["disagreement", CONFLICT])
                for _ in range(3)]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed"], 3)
        self.assertEqual(census["routed_identity_valid"], 0)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["duplicate_event_rows"], 3)
        self.assertEqual(census["classes"]["disagreement"]
                         ["present"], 1)
        self.assertEqual(census["classes"]["disagreement"]
                         ["decided"], 0)
        self.assertEqual(census["classes"][CONFLICT]["present"], 1)
        self.assertEqual(census["classes"][CONFLICT]["decided"], 0)
        self.assertEqual(
            census["classes"][CONFLICT]["decided_event_ids"], [])
        self.assertEqual(census["model_decided"], 0)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        self.assert_blocked(
            census, "duplicate_event_rows_present")

    def test_integer_event_id_rows_are_not_distinct_fixtures(self):
        rows = [
            judge_row(7, ["odds_anomaly", CONFLICT]),
            judge_row(7, ["no_bet_vs_pick", CONFLICT]),
            judge_row(7, ["low_margin", "disagreement", CONFLICT]),
        ]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed"], 3)
        self.assertEqual(census["routed_identity_valid"], 0)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["identity_unknown_rows"], 3)
        self.assertEqual(census["invalid_event_id_rows"], 3)
        self.assertEqual(census["duplicate_event_rows"], 0)
        self.assertEqual(census["model_decided"], 0)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        for name in ("odds_anomaly", "no_bet_vs_pick",
                     "low_margin", "disagreement", CONFLICT):
            self.assertEqual(census["classes"][name]["decided"], 0)
            self.assertEqual(
                census["classes"][name]["decided_event_ids"], [])
        self.assert_blocked(
            census, "invalid_event_id_rows_present")

    def test_missing_event_id_rows_block_without_row_fallback(self):
        rows = decided_rows()
        for row in rows[:3]:
            del row["event_id"]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed_identity_valid"], 1)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["invalid_event_id_rows"], 3)
        self.assertEqual(census["model_decided"], 1)
        self.assertEqual(census["distinct_decided_fixtures"], 1)
        carriers = []
        for row in census["classes"].values():
            carriers.extend(row["decided_event_ids"])
        self.assertNotIn("row-0", carriers)
        self.assertNotIn("row-1", carriers)
        self.assertNotIn("row-2", carriers)
        self.assert_blocked(
            census, "invalid_event_id_rows_present")

    def test_duplicate_with_no_trigger_row_blocks_routed_row(self):
        rows = decided_rows()
        rows.append(no_trigger_row("sr:p-odds"))
        census = arb.present_class_census(rows)
        self.assertEqual(census["duplicate_event_rows"], 2)
        self.assertEqual(census["duplicate_event_ids"],
                         ["sr:p-odds"])
        self.assertEqual(census["unknown"], 2)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["decided"], 0)
        self.assert_blocked(
            census, "duplicate_event_rows_present")

    def test_audit_only_coverage_is_named_vacuous(self):
        rows = [audit_decided_row("sr:audit-%d" % index)
                for index in range(3)]
        census = arb.present_class_census(rows)
        self.assertTrue(
            census["non_audit_present_class_proof_met"])
        self.assertTrue(census["non_audit_coverage_vacuous"])
        self.assertEqual(census["audit_proof_state"],
                         "present_covered")
        self.assertEqual(census["present_classes"],
                         ["agreement_audit_sample"])
        self.assertEqual(census["gap_class"], "none_audit_covered")
        self.assertFalse(census["ruling_coverable"])
        self.assertEqual(census["caller_record_scope_required"],
                         "every_board_record")


class CanonicalIdentityTests(unittest.TestCase):
    """Lane815: padded and None-string identity cannot count.

    Producer exact form: stripped empty or stripped exact None
    is no identity, and the bucket identity is a plain string
    conversion, so a missing identity arrives as the string
    None. Canonical identity is the stripped spelling, with
    invisible format characters removed (every Unicode
    category Cf character plus U+034F, lane840), keyed
    everywhere.
    """

    def assert_blocked(self, census, name):
        self.assertFalse(
            census["non_audit_present_class_proof_met"])
        self.assertEqual(census["gap_class"], "wider_uncovered")
        self.assertFalse(census["ruling_coverable"])
        self.assertIn(name, census["uncovered_names"])

    def test_padded_duplicate_split_classes_covers_neither(self):
        for padded in (" sr:dup ", "\u00a0sr:dup\u00a0",
                       "\u2003sr:dup\t", "sr:\u200bdup",
                       "\ufeffsr:dup"):
            with self.subTest(padded=repr(padded)):
                rows = [
                    judge_row("sr:dup", ["odds_anomaly", CONFLICT]),
                    judge_row(padded, ["no_bet_vs_pick", CONFLICT]),
                    judge_row("sr:margin",
                              ["low_margin", "disagreement",
                               CONFLICT]),
                    judge_row("sr:disagree",
                              ["disagreement", CONFLICT]),
                ]
                census = arb.present_class_census(rows)
                self.assertEqual(census["duplicate_event_rows"], 2)
                self.assertEqual(census["duplicate_event_ids"],
                                 ["sr:dup"])
                self.assertEqual(census["invalid_event_id_rows"], 0)
                self.assertEqual(census["unknown"], 2)
                self.assertEqual(
                    census["classes"]["odds_anomaly"]["present"], 1)
                self.assertEqual(
                    census["classes"]["odds_anomaly"]["decided"], 0)
                self.assertEqual(
                    census["classes"]["no_bet_vs_pick"]["decided"],
                    0)
                self.assertEqual(census["classes"][CONFLICT]
                                 ["present"], 3)
                self.assertEqual(census["distinct_decided_fixtures"],
                                 2)
                self.assertEqual(census["model_decided"], 2)
                self.assert_blocked(
                    census, "duplicate_event_rows_present")

    def test_whitespace_only_rows_are_not_distinct_fixtures(self):
        rows = [
            judge_row(" ", ["odds_anomaly", CONFLICT]),
            judge_row("\u00a0\u2003", ["no_bet_vs_pick", CONFLICT]),
            judge_row("\t\n", ["low_margin", "disagreement",
                                CONFLICT]),
        ]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed_identity_valid"], 0)
        self.assertEqual(census["invalid_event_id_rows"], 3)
        self.assertEqual(census["duplicate_event_rows"], 0)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        self.assertEqual(census["model_decided"], 0)
        for row in census["classes"].values():
            self.assertEqual(row["decided"], 0)
            self.assertEqual(row["decided_event_ids"], [])
        self.assert_blocked(census, "invalid_event_id_rows_present")

    def test_none_string_rows_block_and_earn_no_coverage(self):
        rows = [
            judge_row("None", ["odds_anomaly", CONFLICT]),
            judge_row(" None ", ["no_bet_vs_pick", CONFLICT]),
            judge_row("\u00a0None\u00a0",
                      ["low_margin", "disagreement", CONFLICT]),
        ]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed_identity_valid"], 0)
        self.assertEqual(census["invalid_event_id_rows"], 3)
        self.assertEqual(census["duplicate_event_rows"], 0)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        self.assertEqual(census["model_decided"], 0)
        self.assert_blocked(census, "invalid_event_id_rows_present")
        # One None-string row beside covered primaries blocks
        # proof even though distinct decided stays four.
        census = arb.present_class_census(
            decided_rows()
            + [judge_row("None", ["disagreement", CONFLICT])])
        self.assertEqual(census["invalid_event_id_rows"], 1)
        self.assertEqual(census["unknown"], 1)
        self.assertEqual(census["distinct_decided_fixtures"], 4)
        self.assert_blocked(census, "invalid_event_id_rows_present")

    def test_padded_single_identity_carrier_prints_canonical(self):
        for padded in (" sr:p-odds ", "\u00a0sr:p-odds\u2003",
                       "\ufeffsr:p-odds"):
            with self.subTest(padded=repr(padded)):
                rows = decided_rows()
                rows[0] = judge_row(
                    padded,
                    ["odds_anomaly", "disagreement", "low_margin",
                     CONFLICT])
                census = arb.present_class_census(rows)
                self.assertEqual(census["unknown"], 0)
                self.assertEqual(census["duplicate_event_rows"], 0)
                self.assertEqual(census["invalid_event_id_rows"], 0)
                self.assertEqual(census["distinct_decided_fixtures"],
                                 4)
                self.assertEqual(
                    census["classes"]["odds_anomaly"]
                    ["decided_event_ids"], ["sr:p-odds"])
                self.assertTrue(
                    census["non_audit_present_class_proof_met"])
                self.assertEqual(census["gap_class"],
                                 "audit_absence_only")
                self.assertTrue(census["ruling_coverable"])

    def test_invisible_format_duplicate_split_covers_neither(self):
        # Lane840: every Unicode category Cf character plus
        # U+034F combining grapheme joiner is invisible, so a
        # spelling carrying one is the same fixture. Split
        # across odds and no-bet it must cover neither class.
        variants = (
            "sr:dup\u2060", "sr:\u2060dup", "sr:dup\u00ad",
            "sr:dup\u034f", "sr:\u034fdup", "sr:dup\u061c",
            "sr:dup\u180e", "sr:dup\u2064", "sr:dup\ufff9",
            "sr:dup\u0600",
        )
        for variant in variants:
            with self.subTest(variant=repr(variant)):
                rows = [
                    judge_row("sr:dup", ["odds_anomaly", CONFLICT]),
                    judge_row(variant, ["no_bet_vs_pick", CONFLICT]),
                    judge_row("sr:margin",
                              ["low_margin", "disagreement",
                               CONFLICT]),
                    judge_row("sr:disagree",
                              ["disagreement", CONFLICT]),
                ]
                census = arb.present_class_census(rows)
                self.assertEqual(census["duplicate_event_rows"], 2)
                self.assertEqual(census["duplicate_event_ids"],
                                 ["sr:dup"])
                self.assertEqual(census["invalid_event_id_rows"], 0)
                self.assertEqual(census["unknown"], 2)
                self.assertEqual(
                    census["classes"]["odds_anomaly"]["decided"], 0)
                self.assertEqual(
                    census["classes"]["no_bet_vs_pick"]["decided"],
                    0)
                self.assertEqual(census["distinct_decided_fixtures"],
                                 2)
                self.assertEqual(census["model_decided"], 2)
                self.assert_blocked(
                    census, "duplicate_event_rows_present")
        # A trailing format variant beside covered primaries
        # duplicates the primary and blocks proof.
        census = arb.present_class_census(
            decided_rows()
            + [judge_row("sr:p-odds\u2060",
                         ["disagreement", CONFLICT])])
        self.assertEqual(census["duplicate_event_rows"], 2)
        self.assertEqual(census["duplicate_event_ids"],
                         ["sr:p-odds"])
        self.assertEqual(census["unknown"], 2)
        self.assertEqual(census["distinct_decided_fixtures"], 3)
        self.assertEqual(
            census["classes"]["odds_anomaly"]["decided"], 0)
        self.assert_blocked(census, "duplicate_event_rows_present")

    def test_format_only_and_format_none_rows_are_invalid(self):
        rows = [
            judge_row("\u2060", ["odds_anomaly", CONFLICT]),
            judge_row("\u00ad\u034f\u061c",
                      ["no_bet_vs_pick", CONFLICT]),
            judge_row("No\u2060ne",
                      ["low_margin", "disagreement", CONFLICT]),
        ]
        census = arb.present_class_census(rows)
        self.assertEqual(census["routed_identity_valid"], 0)
        self.assertEqual(census["invalid_event_id_rows"], 3)
        self.assertEqual(census["duplicate_event_rows"], 0)
        self.assertEqual(census["unknown"], 3)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        self.assertEqual(census["model_decided"], 0)
        self.assert_blocked(census, "invalid_event_id_rows_present")

    def test_named_invisible_limits_stay_distinct(self):
        # Named limits, not folded: combining marks and
        # variation selectors shape visible text, braille
        # blank and object replacement are symbols, Hangul
        # fillers are letters, and case and internal ordinary
        # space have no producer folding evidence. Each
        # spelling stays a distinct fixture beside sr:dup.
        variants = (
            "sr:dup\u0301", "sr:dup\ufe0f", "sr:dup\u2800",
            "sr:dup\u3164", "sr:dup\uffa0", "sr:dup\ufffc",
            "SR:DUP", "sr: dup",
        )
        for variant in variants:
            with self.subTest(variant=repr(variant)):
                rows = [
                    judge_row("sr:dup", ["odds_anomaly", CONFLICT]),
                    judge_row(variant, ["no_bet_vs_pick", CONFLICT]),
                    judge_row("sr:margin",
                              ["low_margin", "disagreement",
                               CONFLICT]),
                    judge_row("sr:disagree",
                              ["disagreement", CONFLICT]),
                ]
                census = arb.present_class_census(rows)
                self.assertEqual(census["duplicate_event_rows"], 0)
                self.assertEqual(census["invalid_event_id_rows"], 0)
                self.assertEqual(census["unknown"], 0)
                self.assertEqual(census["distinct_decided_fixtures"],
                                 4)
                self.assertTrue(
                    census["non_audit_present_class_proof_met"])
                self.assertEqual(census["gap_class"],
                                 "audit_absence_only")
                self.assertTrue(census["ruling_coverable"])


if __name__ == "__main__":
    unittest.main()
