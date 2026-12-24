"""23 Dec 2026: Arbiter finals lived only in sidecar files.

The fresh board shipped slips built from pre-Arbiter verdicts:
76 selections, headline pool 2, 9 games booked, most slips empty,
while the Arbiter sidecar held 21 bookable clean legs. The
producer must promote its applied finals into the canonical
verdicts.json and slips.json every consumer reads, keep the
pre-Arbiter source for reruns, and never carry gate labels that
judged the GOAT leg onto a different chosen leg.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer  # noqa: E402
import arbiter_producers  # noqa: E402
import oracle_adapter  # noqa: E402
import release_gates  # noqa: E402

WAT = timezone(timedelta(hours=1))


def selection_row():
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    return {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "slip_eligible": True, "gate_labels": ["clean"],
        "thin_data": False, "implied_prob": 64.0, "ev_value": -2.0,
        "data_score_published": 65,
        "story_pick": {"family": "totals", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.40,
                       "confidence": 72.0, "story": "GOALS"},
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40,
                "confidence": 72.0, "combined_score": 50,
                "implied_prob": 68.0}},
        },
    }


def oracle_no_pick():
    return [{
        "status": "no_bet", "chosen": None,
        "no_bet_reason": "insufficient stats: venue matches home 0",
        "reason": "insufficient stats: venue matches home 0",
        "story_scores": {}, "story_unscored": {}, "coverage": {},
        "stats_src": None, "fixture_class": "senior",
        "priced_market_keys": [], "missing_features": [],
        "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION}]


class CanonicalPromotionTest(unittest.TestCase):
    def run_main(self, tmp):
        with mock.patch.object(
                arbiter_producers.oracle_adapter, "run_oracle_many",
                return_value=oracle_no_pick()), mock.patch.object(
                producer.arbiter_judge, "default_judge_checker",
                return_value=None):
            return producer.main(["--run-dir", tmp])

    def test_main_promotes_finals_to_canonical_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            envelope = {"date": "2026-12-23", "run": "fresh",
                        "fixture_universe_event_ids": ["sr:1"],
                        "verdicts": [selection_row()]}
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump(envelope, fh)
            self.assertEqual(self.run_main(tmp), 0)
            with open(os.path.join(tmp, "verdicts.json")) as fh:
                canonical = json.load(fh)
            self.assertEqual(canonical["date"], "2026-12-23")
            self.assertEqual(
                canonical["fixture_universe_event_ids"], ["sr:1"])
            self.assertTrue(canonical["arbiter_promoted"])
            row = canonical["verdicts"][0]
            self.assertEqual(row["arbiter"]["mode"], "live")
            self.assertEqual(row["outcome"], "Over 1.5")
            with open(os.path.join(
                    tmp, "verdicts_pre_arbiter.json")) as fh:
                pre = json.load(fh)
            self.assertNotIn("arbiter", pre["verdicts"][0])
            with open(os.path.join(tmp, "slips.json")) as fh:
                slips = json.load(fh)
            self.assertTrue(slips["slips"])
            # Rerun reads the pre-Arbiter source, never treats the
            # Arbiter final as the GOAT pick, and stays promoted.
            self.assertEqual(self.run_main(tmp), 0)
            with open(os.path.join(tmp, "verdicts.json")) as fh:
                again = json.load(fh)
            self.assertEqual(again["verdicts"][0]["outcome"], "Over 1.5")
            self.assertEqual(
                again["verdicts"][0]["arbiter"]["mode"], "live")

    def test_different_leg_drops_stale_gate_labels(self):
        row = selection_row()
        row["gate_labels"] = ["story_unaligned", "negative_ev",
                              "audit_not_supported", "data_thin"]
        result = {"fixtures": [{
            "event_id": "sr:1",
            "final_pick": {"market": "1X2", "specifier": "",
                           "outcome": "Home", "odds": 1.10,
                           "probability": 0.92,
                           "chosen_engine": "oracle",
                           "agreement": False, "thin_data": False,
                           "data_tier": "full",
                           "lower_bound_ev": -5.0},
            "record": {"slip_eligible": True, "path": "deterministic",
                       "reason": "chosen_b", "gate_failures": {}},
            "goat_card": {"leg": {"market_name": "Over/Under",
                                  "specifier": "total=1.5",
                                  "outcome": "Over 1.5"}, "core": {}},
            "oracle_card": {"leg": {"market_name": "1X2",
                                    "specifier": "",
                                    "outcome": "Home"},
                            "core": {"audit": {"status": "SUPPORTED"}}},
            "presentation": None}]}
        applied = producer.apply_to_verdicts(result, [row])
        self.assertEqual(applied[0]["outcome"], "Home")
        self.assertEqual(applied[0]["gate_labels"],
                         ["arbiter_chosen_leg_regate"])

    def test_release_gate_refuses_unpromoted_board(self):
        # The automatic pipeline body never ran the producer, so a
        # GOAT-only board could ship silently. The release gate is
        # the backstop: an unpromoted canonical board withholds and
        # names the producer step. A promoted board passes this
        # check; every other fence still judges it.
        card = selection_row()
        board = {"cards": [card], "slips": [],
                 "arbiter_promoted": False,
                 "booking_time": datetime.now(WAT).isoformat()}
        gate = release_gates.release_gate(board)
        self.assertFalse(gate["checks"]["arbiter_promotion"]["passed"])
        self.assertIn(
            "arbiter_producer",
            gate["checks"]["arbiter_promotion"]["failures"][0])
        card["arbiter"] = {"mode": "live", "chosen_engine": "goat"}
        board["arbiter_promoted"] = True
        gate = release_gates.release_gate(board)
        self.assertTrue(gate["checks"]["arbiter_promotion"]["passed"])


    def test_early_stamped_rows_do_not_block_main_producer(self):
        # 24 Dec 2026: the main merge appends early verdicts that
        # carry Arbiter stamps from the early producer. Those row
        # stamps must not make the main producer treat its first
        # run as a rerun of a promoted board with no kept source.
        early = selection_row()
        early["eventId"] = "sr:early"
        early["arbiter"] = {"mode": "live", "chosen_engine": "goat"}
        main = selection_row()
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"date": "2026-12-24",
                           "verdicts": [early, main]}, fh)
            envelope, kept = producer._source_envelope(tmp)
            self.assertFalse(kept)
            self.assertEqual(len(envelope["verdicts"]), 2)
            # A promoted envelope with no kept source still
            # fails closed by name.
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"arbiter_promoted": True,
                           "verdicts": [early, main]}, fh)
            with self.assertRaises(ValueError):
                producer._source_envelope(tmp)



if __name__ == "__main__":
    unittest.main()
