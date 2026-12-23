"""Joining layer repair tests.

Each engine card carries that engine own evidence. Oracle runs
exactly as imported and never as a copied producer card. The fact
check actually runs where the design
calls for it, and printed words never claim a fact check that did
not run. Slips fill through the repository slip builder from the
Arbiter final picks. Thin listing picks are named thin.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core
import arbiter_live
import arbiter_producer as producer
import arbiter_producers
import oracle_adapter

WAT = timezone(timedelta(hours=1))


def row(**over):
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    out = {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "implied_prob": 68.0, "combined_score": 80, "lb_ev": 0.02,
        "data_score_published": 65, "gate_labels": [],
        "odds_age_s": 120,
        "story_pick": {"family": "totals", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.40,
                       "confidence": 72.0, "story": "GOALS"},
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
                "combined_score": 80, "implied_prob": 68.0}},
            "btts": {"best_line": {
                "market": "Both Teams To Score", "specifier": "",
                "outcome": "Yes", "odds": 1.85, "confidence": 58.0,
                "combined_score": 45, "implied_prob": 52.0}},
        },
    }
    out.update(over)
    return out


def build(rows):
    # Imported Oracle returns its own honest no pick here. The
    # real imported run through this seam is proven in
    # test_arbiter_oracle_contract, so these joining cases stay
    # fast without inventing an Oracle pick.
    oracle_no_pick = [{
        "status": "no_bet", "chosen": None,
        "no_bet_reason": "insufficient stats: venue matches home 0",
        "reason": "insufficient stats: venue matches home 0",
        "story_scores": {}, "story_unscored": {}, "coverage": {},
        "stats_src": None, "fixture_class": "senior",
        "priced_market_keys": [], "missing_features": [],
        "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION}]
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
            json.dump({"verdicts": rows}, fh)
        with mock.patch.object(
                arbiter_producers.oracle_adapter, "run_oracle_many",
                return_value=oracle_no_pick):
            return producer.build(tmp)


class JoiningLayer(unittest.TestCase):
    def test_oracle_card_does_not_copy_goat_evidence(self):
        result, _rows, _selected = build([row()])
        fixture = result["fixtures"][0]
        goat = fixture["goat_card"]
        oracle = fixture["oracle_card"]
        self.assertNotEqual(goat["coverage"], oracle["coverage"])
        self.assertEqual(oracle["core"]["engine_version"],
                         oracle_adapter.ORACLE_VERSION)
        self.assertIn("oracle exactly as imported",
                      oracle["rationale"].lower())
        self.assertNotIn("copied producer",
                         oracle["rationale"].lower())
        self.assertEqual(oracle["decision"], "no_bet")
        self.assertEqual(result["summary"]["chosen"], 1)
        self.assertEqual(
            result["oracle_contract"]["copied_producer_cards"], 0)

    def test_no_forced_supported_audit_stamp(self):
        # The GOAT stamp is supported only because the exact leg,
        # odds and cited bucket evidence re-derive at stamp time.
        # The Oracle no pick card carries no supported stamp.
        result, _rows, _selected = build([row()])
        fixture = result["fixtures"][0]
        goat_audit = fixture["goat_card"]["core"]["audit"]
        self.assertEqual(goat_audit["status"], "SUPPORTED")
        self.assertEqual(goat_audit["method"],
                         "rederived_from_bucket_evidence")
        oracle_audit = (fixture["oracle_card"].get("core")
                        or {}).get("audit") or {}
        self.assertNotEqual(oracle_audit.get("status"), "SUPPORTED")

    def test_bound_goat_audit_is_carried_exactly(self):
        bound = row(goal_verifier={"evidence_audit": {
            "verdict": "SUPPORTED", "audited_market": "Over/Under",
            "audited_specifier": "total=1.5",
            "audited_outcome": "Over 1.5", "audited_odds": 1.40,
            "ts": datetime.now(WAT).timestamp()}})
        result, _rows, _selected = build([bound])
        goat = result["fixtures"][0]["goat_card"]
        audit = goat["core"]["audit"]
        self.assertEqual(audit["status"], "SUPPORTED")
        self.assertEqual(audit["leg"]["outcome"], "Over 1.5")
        self.assertEqual(audit["odds"], 1.40)

    def test_factcheck_actually_runs_and_words_are_truthful(self):
        result, _rows, _selected = build([row()])
        record = result["fixtures"][0]["record"]
        if record["path"] in ("factcheck", "deterministic_fallback"):
            self.assertGreater(record["factcheck"]["attempts"], 0)
            self.assertEqual(
                record["factcheck"]["model"],
                "deterministic-evidence-checker-v1")
        text = result["fixtures"][0]["presentation"]["paragraph"]
        self.assertNotIn("killed the weaker premise", text)
        self.assertEqual(result["summary"]["factcheck_ran"],
                         result["summary"]["factcheck_needed"])

    def test_reason_never_claims_factcheck_that_did_not_run(self):
        text = arbiter_live._reason({
            "path": "deterministic_fallback",
            "reason": "factcheck_unavailable_scorecard_stands",
            "factcheck": {"attempts": 0}})
        self.assertIn("No model fact check ran", text)
        self.assertNotIn("killed", text)

    def test_deterministic_checker_kills_unsupported_premise(self):
        packet = {
            "offered_legs": [{"market": "Over/Under",
                              "specifier": "total=1.5",
                              "outcome": "Over 1.5"}],
            "evidence_ids": ["ev1"],
            "candidates": {
                "A": {"verdict": "pick",
                      "leg": {"market": "Over/Under",
                              "specifier": "total=1.5",
                              "outcome": "Over 1.5"},
                      "evidence_ids": ["ev1"],
                      "audit": {"status": "SUPPORTED",
                                "leg": {"market": "Over/Under",
                                        "specifier": "total=1.5",
                                        "outcome": "Over 1.5"}},
                      "interim_probability": 0.70,
                      "fair_probability": 0.68,
                      "coverage": {"form": "fresh"}},
                "B": {"verdict": "pick",
                      "leg": {"market": "Both Teams To Score",
                              "specifier": "", "outcome": "Yes"},
                      "evidence_ids": [],
                      "audit": {"status": "UNVERIFIABLE", "leg": None},
                      "interim_probability": 0.97,
                      "fair_probability": 0.52,
                      "coverage": {"form": "missing"}},
            },
        }
        out = arbiter_core.deterministic_evidence_checker(packet)
        self.assertEqual(out["verdict"], "A_stands")
        self.assertTrue(out["killed_premises"])

    def test_slips_fill_through_repository_builder(self):
        result, rows, _selected = build([row()])
        slips = result["repository_slips"]
        self.assertEqual(slips["source"], "repository_slip_builder")
        self.assertEqual(slips["pool"], "arbiter_final_picks_only")
        self.assertEqual(slips["status"], "built")
        self.assertEqual(slips["final_picks_in_pool"], 1)
        self.assertTrue(slips["categories"])
        applied = producer.apply_to_verdicts(result, rows)
        self.assertEqual(applied[0]["arbiter"]["mode"], "live")

    def test_thin_listing_pick_is_named_thin(self):
        thin = row(thin_data=True, listing_only=True,
                   data_score_published=20)
        result, rows, _selected = build([thin])
        fixture = result["fixtures"][0]
        self.assertTrue(fixture["final_pick"]["thin_data"])
        self.assertEqual(fixture["presentation"]["data_tier"], "thin")
        self.assertIn("Thin data",
                      fixture["presentation"]["paragraph"])
        applied = producer.apply_to_verdicts(result, rows)
        self.assertTrue(applied[0]["thin_data"])
        self.assertEqual(applied[0]["data_tier"], "thin")
        for info in result["repository_slips"]["categories"].values():
            for leg in info["legs"]:
                self.assertFalse(leg["thin_data"])


if __name__ == "__main__":
    unittest.main()
