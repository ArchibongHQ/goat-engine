"""22 Dec 2026 withheld board: the Arbiter producer stamped a bound
UNVERIFIABLE stub (no audit had run yet) and the re-audit repair only
re-audited stale rows, so the stub blocked every slip leg. A stub or
missing audit must get a fresh real audit; a real UNVERIFIABLE audit
with evidence stays blocked and is never re-audited in a loop."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import repair_evidence as repair  # noqa: E402


def row(audit="stub"):
    v = {"eventId": "sr:match:1", "verdict": "SELECTION",
         "market": "Over/Under", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.49}
    if audit == "stub":
        v["goal_verifier"] = {"evidence_audit": {
            "verdict": "UNVERIFIABLE", "audited_market": "Over/Under",
            "audited_specifier": "total=1.5",
            "audited_outcome": "Over 1.5", "audited_odds": 1.49}}
        v["evidence_audit_stale"] = False
    elif audit == "real_unverifiable":
        v["goal_verifier"] = {"evidence_audit": {
            "verdict": "UNVERIFIABLE", "audited_market": "Over/Under",
            "audited_specifier": "total=1.5",
            "audited_outcome": "Over 1.5", "audited_odds": 1.49,
            "evidence": "no computable basis in the record",
            "flags": ["NO_BASIS"], "recomputed_prob": None}}
        v["evidence_audit_stale"] = False
    return v


def fresh(verdict, record):
    return {"verdict": "SUPPORTED", "recomputed_prob": 64.3,
            "delta_pts": 0.1, "flags": [],
            "evidence": "lambda_total 2.19, Poisson P=64.3%"}


class AuditStubReauditTest(unittest.TestCase):
    def test_bound_stub_gets_fresh_audit(self):
        out, stats = repair.repair_verdicts(
            {"verdicts": [row()]}, reaudit_fn=fresh,
            enrichment={"sr:match:1": {"x": 1}})
        audit = out["verdicts"][0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertEqual(stats["reaudited"], 1)

    def test_missing_audit_gets_fresh_audit(self):
        out, stats = repair.repair_verdicts(
            {"verdicts": [row(audit=None)]}, reaudit_fn=fresh,
            enrichment={"sr:match:1": {"x": 1}})
        audit = out["verdicts"][0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertEqual(stats["reaudited"], 1)

    def test_real_unverifiable_stays_blocked_no_loop(self):
        calls = []

        def counting(verdict, record):
            calls.append(1)
            return fresh(verdict, record)

        out, stats = repair.repair_verdicts(
            {"verdicts": [row(audit="real_unverifiable")]},
            reaudit_fn=counting, enrichment={"sr:match:1": {"x": 1}})
        audit = out["verdicts"][0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertEqual(calls, [])
        self.assertEqual(stats["reaudited"], 0)

    def test_stub_without_reaudit_fn_stays_blocked(self):
        out, stats = repair.repair_verdicts({"verdicts": [row()]})
        audit = out["verdicts"][0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertEqual(stats["reaudited"], 0)

    def test_reaudit_failure_keeps_stub_blocked(self):
        def boom(verdict, record):
            raise ValueError("no enrichment record")

        out, stats = repair.repair_verdicts(
            {"verdicts": [row()]}, reaudit_fn=boom, enrichment={})
        audit = out["verdicts"][0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertEqual(stats["reaudit_failed"], 1)


if __name__ == "__main__":
    unittest.main()
