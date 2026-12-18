import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import build_report as br
import coherence_gate as cg
import engine_selfcheck as es
import repair_evidence as rep


def kasimpasa():
    audit = {"verdict": "SUPPORTED", "delta_pts": 0.1, "flags": [],
             "evidence": "away or Over 2.5 recomputed 81.0%"}
    cg.stamp_evidence_audit(audit, {
        "eventId": "sr:match:72723396", "market": "Away Team Or Over X.5",
        "outcome": "Yes", "specifier": "total=2.5", "odds": 1.19})
    return {"eventId": "sr:match:72723396", "verdict": "SELECTION",
            "home": "Kasimpasa Istanbul", "away": "Fenerbahce Istanbul",
            "market": "Home Team Total Corners", "outcome": "Over 3.5",
            "specifier": "total=3.5", "odds": 1.83,
            "evidence_audit_stale": False,
            "gate_labels": ["story_unaligned"],
            "goal_verifier": {"action": "KEEP", "evidence_audit": audit}}


def bound_pick():
    v = kasimpasa()
    v.update({"market": "Away Team Or Over X.5", "outcome": "Yes",
              "specifier": "total=2.5", "odds": 1.19})
    return v


class TestStampAndStale(unittest.TestCase):
    def test_stamp_records_exact_key(self):
        ea = kasimpasa()["goal_verifier"]["evidence_audit"]
        self.assertEqual(ea["audited_market"], "Away Team Or Over X.5")
        self.assertEqual(ea["audited_outcome"], "Yes")
        self.assertEqual(ea["audited_specifier"], "total=2.5")
        self.assertEqual(ea["audited_odds"], 1.19)
        self.assertEqual(ea["evidence_key"]["market"],
                         "Away Team Or Over X.5")

    def test_kasimpasa_wrong_market_is_stale_and_downgraded(self):
        v = kasimpasa()
        stale, described = cg.audit_stale(v)
        self.assertTrue(stale)
        self.assertIn("Away Team Or Over X.5", described)
        cg.apply_evidence_binding(v)
        self.assertTrue(v["evidence_audit_stale"])
        ea = v["goal_verifier"]["evidence_audit"]
        self.assertEqual(ea["verdict"], "UNVERIFIABLE")
        self.assertEqual(ea["verdict_before_downgrade"], "SUPPORTED")
        self.assertEqual(v["evidence_audit_accepted_verdict"],
                         "UNVERIFIABLE")
        self.assertIn("evidence_audit_stale", v["gate_labels"])
        self.assertIn("audit_unverifiable", v["gate_labels"])
        self.assertIn("evidence_audit_stale",
                      cg.coherence_violations(v))

    def test_bound_pick_keeps_supported(self):
        v = bound_pick()
        cg.apply_evidence_binding(v)
        self.assertFalse(v["evidence_audit_stale"])
        self.assertEqual(
            v["goal_verifier"]["evidence_audit"]["verdict"], "SUPPORTED")
        self.assertNotIn("audit_unverifiable", v["gate_labels"])

    def test_odds_only_change_is_stale_exact_key(self):
        v = bound_pick()
        v["odds"] = 1.25
        self.assertTrue(cg.audit_stale(v)[0])

    def test_unbound_supported_downgraded_not_supported_kept(self):
        v = bound_pick()
        del v["goal_verifier"]["evidence_audit"]["evidence_key"]
        for k in list(v["goal_verifier"]["evidence_audit"]):
            if k.startswith("audited_"):
                del v["goal_verifier"]["evidence_audit"][k]
        cg.apply_evidence_binding(v)
        self.assertTrue(v["evidence_audit_stale"])
        self.assertEqual(
            v["goal_verifier"]["evidence_audit"]["verdict"],
            "UNVERIFIABLE")
        v2 = kasimpasa()
        v2["goal_verifier"]["evidence_audit"]["verdict"] = \
            "NOT_SUPPORTED"
        cg.apply_evidence_binding(v2)
        self.assertEqual(
            v2["goal_verifier"]["evidence_audit"]["verdict"],
            "NOT_SUPPORTED")
        self.assertIn("audit_not_supported", v2["gate_labels"])

    def test_no_audit_is_not_stale(self):
        v = {"market": "1X2", "outcome": "Home", "specifier": "",
              "odds": 2.0}
        self.assertEqual(cg.audit_stale(v), (False, ""))

    def test_selfcheck_binding_includes_odds(self):
        v = bound_pick()
        self.assertTrue(es.evidence_binding_status(v)["bound"])
        v["odds"] = 9.99
        self.assertFalse(es.evidence_binding_status(v)["bound"])
        self.assertEqual(es.accepted_audit_label(v), "UNVERIFIABLE")


class TestVerifierCounts(unittest.TestCase):
    def result(self):
        return {"verdict": "PASS_WITH_SWAPS",
                "summary": {"swaps": 11, "corrections": 0,
                            "labels": 75, "keep": 72},
                "reverted_swaps": ["sr:match:%d" % i
                                   for i in range(11)],
                "p1_findings": [{"rule": "R27", "text": "keep me"}],
                "legs": []}

    def test_proposed_shipped_reverted_labels(self):
        c = es.verifier_reporting_counts(self.result())
        self.assertEqual(c["swaps_proposed"], 11)
        self.assertEqual(c["swaps_shipped"], 0)
        self.assertEqual(c["swaps_reverted"], 11)
        self.assertEqual(c["labels"], 75)
        line = es.format_verifier_counts(c)
        for token in ("proposed=11", "shipped=0", "reverted=11",
                      "labels=75"):
            self.assertIn(token, line)

    def test_no_pass_with_swaps_when_shipped_zero(self):
        word, label = es.verifier_verdict_word(
            swaps_proposed=11, swaps_shipped=0, corrections=0,
            labels=75)
        self.assertEqual(word, "PASS_LABELLED")
        word, _ = es.verifier_verdict_word(
            swaps_proposed=11, swaps_shipped=3, corrections=0,
            labels=75)
        self.assertEqual(word, "PASS_WITH_SWAPS")
        word, _ = es.verifier_verdict_word(
            swaps_proposed=0, swaps_shipped=0, corrections=0,
            labels=0)
        self.assertEqual(word, "PASS")

    def test_report_headline_counts_and_no_false_pass(self):
        line = br.verifier_headline(self.result(), swap_records=11,
                                    correction_records=0,
                                    label_records=75)
        self.assertIn("proposed 11", line)
        self.assertIn("shipped 0", line)
        self.assertIn("reverted 11", line)
        self.assertIn("labels 75", line)
        self.assertNotIn("PASS_WITH_SWAPS", line)

    def test_report_audit_verdict_downgrades_stale_supported(self):
        self.assertEqual(br._audit_verdict(kasimpasa()),
                         "UNVERIFIABLE")
        self.assertEqual(br._audit_verdict(bound_pick()), "SUPPORTED")


class TestRepair(unittest.TestCase):
    def test_repair_with_reference_marks_stale_keeps_picks(self):
        final = kasimpasa()
        reference = bound_pick()
        doc = {"date": "2026-12-18", "verdicts": [final]}
        before = copy.deepcopy(final)
        out, stats = rep.repair_verdicts(
            doc, reference_verdicts=[reference])
        v = out["verdicts"][0]
        for k in ("market", "outcome", "specifier", "odds", "eventId"):
            self.assertEqual(v[k], before[k])
        self.assertTrue(v["evidence_audit_stale"])
        self.assertEqual(
            v["goal_verifier"]["evidence_audit"]["verdict"],
            "UNVERIFIABLE")
        self.assertEqual(stats["stale"], 1)
        self.assertEqual(stats["downgraded"], 1)
        # Idempotent.
        out2, stats2 = rep.repair_verdicts(
            out, reference_verdicts=[reference])
        self.assertEqual(out2, out)
        self.assertEqual(stats2["downgraded"], 0)

    def test_reaudit_repairs_odds_drift_and_market_mismatch(self):
        calls = []

        def fake_audit(verdict, enrichment=None):
            calls.append((verdict["market"], enrichment))
            return {"verdict": "SUPPORTED", "delta_pts": 0.2,
                    "flags": [], "evidence": "fresh recompute"}

        drift = bound_pick()
        drift["odds"] = 1.31
        mismatch = kasimpasa()
        out, stats = rep.repair_verdicts(
            {"verdicts": [drift, mismatch]},
            reaudit_fn=fake_audit,
            enrichment={drift["eventId"]: {"eventId": drift["eventId"]}})
        self.assertEqual(stats["reaudited"], 2)
        self.assertEqual(stats["stale"], 0)
        for v in out["verdicts"]:
            self.assertFalse(v["evidence_audit_stale"])
            ea = v["goal_verifier"]["evidence_audit"]
            self.assertEqual(ea["verdict"], "SUPPORTED")
            self.assertEqual(ea["evidence_key"]["market"], v["market"])
            self.assertEqual(ea["evidence_key"]["odds"], v["odds"])
            self.assertIn("evidence_audit_superseded",
                          v["goal_verifier"])
        # Idempotent: bound rows are not re-audited again.
        out2, stats2 = rep.repair_verdicts(
            out, reaudit_fn=fake_audit)
        self.assertEqual(stats2["reaudited"], 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(out2, out)

    def test_reaudit_failure_stays_stale_downgraded(self):
        def boom(verdict, enrichment=None):
            raise RuntimeError("no basis")

        v = bound_pick()
        v["odds"] = 1.31
        out, stats = rep.repair_verdicts(
            {"verdicts": [v]}, reaudit_fn=boom)
        row = out["verdicts"][0]
        self.assertEqual(stats["reaudited"], 0)
        self.assertEqual(stats["reaudit_failed"], 1)
        self.assertTrue(row["evidence_audit_stale"])
        self.assertEqual(
            row["goal_verifier"]["evidence_audit"]["verdict"],
            "UNVERIFIABLE")
        self.assertIn("reaudit_error", row["goal_verifier"])

    def test_repair_without_reference_unbound_downgrades(self):
        v = bound_pick()
        ea = v["goal_verifier"]["evidence_audit"]
        del ea["evidence_key"]
        for k in list(ea):
            if k.startswith("audited_"):
                del ea[k]
        out, stats = rep.repair_verdicts({"verdicts": [v]})
        self.assertTrue(out["verdicts"][0]["evidence_audit_stale"])
        self.assertEqual(stats["unbound"], 1)


if __name__ == "__main__":
    unittest.main()
