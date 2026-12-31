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
# Stated board time for producer runs, so audit sampling and the
# frozen bucket seed are deterministic across test runs. The
# producer reads the same value from GOAT_REGEN_TIME_WAT.
FIXED_BOARD_TIME = datetime(2027, 6, 15, 10, 0, tzinfo=WAT)


def selection_row(kickoff=None):
    kickoff = kickoff or (datetime.now(WAT) + timedelta(hours=3))
    return {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "slip_eligible": True, "gate_labels": ["clean"],
        "thin_data": False, "implied_prob": 64.0, "ev_value": -2.0,
        # Real verdict rows carry the odds age stamp the
        # slip contract requires; without it every kept
        # slip empties on odds_age_missing.
        "odds_age_hours": 0.1,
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


def oracle_agree():
    """Oracle agrees with the GOAT leg so no judge class is present.

    The judge present-class gate passes vacuously only when no
    trigger exists; with one fixture and disagreement present the
    minimum of three distinct decided fixtures correctly refuses.
    """
    return [{
        "status": "pick",
        "chosen": {
            "book_as": {"market_name": "Over/Under",
                        "specifier": "total=1.5",
                        "selection_desc": "Over 1.5"},
            "odds": 1.40, "p_stats": 0.72, "ev": 0.008,
            "story": "GOALS", "story_strength": 0.8,
            "chosen_by": "imported story selection",
            "rationale": "Agrees with GOAT on the same leg.",
            "evidence_lines": [], "caveats": [],
        },
        "no_bet_reason": None, "story_scores": {"GOALS": 0.8},
        "story_unscored": {}, "coverage": {"stats": 1.0},
        "stats_src": "sidecar", "fixture_class": "senior",
        "priced_market_keys": [["Over/Under", "total=1.5"]],
        "missing_features": [], "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION}]


class CanonicalPromotionTest(unittest.TestCase):
    def run_main(self, tmp):
        def oracle_many(fixtures, now_ts=None):
            return [oracle_agree()[0] for _ in fixtures]
        with mock.patch.object(
                arbiter_producers.oracle_adapter, "run_oracle_many",
                side_effect=oracle_many), mock.patch.object(
                producer.arbiter_judge, "default_judge_checker",
                return_value=producer.arbiter_judge._stamp_production_metadata(lambda packet, feedback=None, route=None: {"verdict": "A_stands", "killed_premises": [], "unsupported_claims": [], "checker_confidence": 0.9, "reason": "packet evidence stands"})):
            return producer.main(["--run-dir", tmp])

    def test_main_promotes_finals_to_canonical_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            envelope = {"date": "2026-12-23", "run": "fresh",
                        "fixture_universe_event_ids": ["sr:1"],
                        "verdicts": [selection_row(
                            FIXED_BOARD_TIME + timedelta(hours=3))]}
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump(envelope, fh)
            with mock.patch.dict(os.environ, {
                    "GOAT_REGEN_TIME_WAT":
                        FIXED_BOARD_TIME.isoformat()}):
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

    def test_early_carryover_stamps_are_not_main_promotion(self):
        # 24 Dec 2026 main board: merge_main appends the early
        # pass verdicts as-is, so two rows carried early Arbiter
        # stamps and early_pass_done into a main envelope with no
        # arbiter_promoted flag and no main sidecars. The producer
        # read any stamped row as main finals, demanded a kept
        # pre-Arbiter source that never existed, and stopped the
        # pipeline. Early stamps prove early promotion only. The
        # main producer must run from this envelope, keep it
        # honestly as the pre-Arbiter source, promote, and rerun
        # idempotently from the kept source. A partial sidecar
        # from an earlier faulted attempt changes none of that.
        early = selection_row(FIXED_BOARD_TIME + timedelta(hours=3))
        early["eventId"] = "sr:2"
        early["early_pass_done"] = True
        early["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": {"source": "arbiter_final",
                           "market": "Over/Under",
                           "outcome": "Over 1.5"}}
        early["arbiter_agreement"] = False
        envelope = {"date": "2026-12-24", "run": "main",
                    "verdicts": [
                        selection_row(
                            FIXED_BOARD_TIME + timedelta(hours=3)),
                        early]}
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump(envelope, fh)
            with open(os.path.join(
                    tmp, "arbiter_record.json"), "w") as fh:
                json.dump({"partial": True}, fh)
            with mock.patch.dict(os.environ, {
                    "GOAT_REGEN_TIME_WAT":
                        FIXED_BOARD_TIME.isoformat()}):
                self.assertEqual(self.run_main(tmp), 0)
                with open(os.path.join(tmp, "verdicts.json")) as fh:
                    canonical = json.load(fh)
                self.assertTrue(canonical["arbiter_promoted"])
                with open(os.path.join(
                        tmp, "verdicts_pre_arbiter.json")) as fh:
                    pre = json.load(fh)
                self.assertNotIn("arbiter_promoted", pre)
                self.assertEqual(len(pre["verdicts"]), 2)
                self.assertTrue(
                    pre["verdicts"][1]["early_pass_done"])
                self.assertEqual(self.run_main(tmp), 0)
            with open(os.path.join(tmp, "verdicts.json")) as fh:
                again = json.load(fh)
            self.assertTrue(again["arbiter_promoted"])

    def test_truly_promoted_missing_source_fails_closed(self):
        # A promoted envelope with no kept source still fails
        # closed by name, whether promotion is proven by the
        # top-level flag or by a stamped row that is not an
        # early carryover row.
        stamped = selection_row()
        stamped["arbiter"] = {"mode": "live",
                              "chosen_engine": "goat"}
        for envelope in (
                {"arbiter_promoted": True, "verdicts": [stamped]},
                {"verdicts": [stamped]}):
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(
                        tmp, "verdicts.json"), "w") as fh:
                    json.dump(envelope, fh)
                with self.assertRaises(ValueError):
                    producer._source_envelope(tmp)

    def test_verifier_labelled_rows_are_not_finals(self):
        # Verifier labels judge the GOAT board. They never make
        # a row an Arbiter final.
        row = selection_row()
        row["verifier_label"] = "VERIFIER_FLAG"
        row["goal_verifier"] = {"action": "KEEP_LABELLED"}
        envelope = {"date": "2026-12-24", "verdicts": [row]}
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump(envelope, fh)
            source, kept = producer._source_envelope(tmp)
            self.assertEqual(source, envelope)
            self.assertFalse(kept)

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
        # Test change reason, 24 Dec 2026: the old assertion
        # pinned gate_labels to the regate tag alone. That
        # shape shipped twenty unlabelled chosen legs and
        # failed the validator with seventy four label
        # findings. Stale board leg labels still drop, and
        # the labels the chosen leg itself proves are stamped
        # in their place. This leg is story unaligned against
        # the Over 1.5 story pick, so that label must stand.
        self.assertEqual(applied[0]["gate_labels"],
                         ["arbiter_chosen_leg_regate",
                          "story_unaligned"])
        for stale in ("negative_ev", "audit_not_supported",
                      "data_thin"):
            self.assertNotIn(stale, applied[0]["gate_labels"])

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
        card["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": {"market": "Over/Under",
                           "specifier": "total=1.5",
                           "outcome": "Over 1.5"}}
        board["arbiter_promoted"] = True
        gate = release_gates.release_gate(board)
        self.assertTrue(gate["checks"]["arbiter_promotion"]["passed"])
        # 24 Dec 2026: promotion flag and stamp were present while
        # a downstream board gate had replaced 45 of 52 finals.
        # Identity, not the flag alone, is the invariant.
        card["market"] = "Both Halves Under X.5"
        card["specifier"] = "total=1.5"
        card["outcome"] = "No"
        gate = release_gates.release_gate(board)
        self.assertFalse(gate["checks"]["arbiter_promotion"]["passed"])
        self.assertIn(
            "differs from Arbiter final",
            gate["checks"]["arbiter_promotion"]["failures"][0])

    def test_release_gate_allows_record_only_final_on_no_bet(self):
        # 24 Dec 2026: the producer keeps a No bet verdict with
        # empty market fields and records the Arbiter final for
        # scoring only, for example a nonsenior thin-data
        # exclusion. That shape is lawful and must not withhold.
        # A No bet card that still carries market fields beside
        # the final is a stripped pick and must withhold.
        card = selection_row()
        card["verdict"] = "NO_BET"
        card["market"] = None
        card["specifier"] = None
        card["outcome"] = None
        card["no_bet_reason"] = "Nonsenior thin data exclusion."
        card["arbiter"] = {
            "mode": "live", "chosen_engine": "oracle",
            "final_pick": {"market": "Double Chance",
                           "specifier": "",
                           "outcome": "Home or Draw"}}
        board = {"cards": [card], "slips": [],
                 "arbiter_promoted": True,
                 "booking_time": datetime.now(WAT).isoformat()}
        gate = release_gates.release_gate(board)
        self.assertTrue(
            gate["checks"]["arbiter_promotion"]["passed"],
            gate["checks"]["arbiter_promotion"]["failures"])
        card["market"] = "Double Chance"
        card["specifier"] = ""
        card["outcome"] = "Home or Draw"
        gate = release_gates.release_gate(board)
        self.assertFalse(gate["checks"]["arbiter_promotion"]["passed"])


if __name__ == "__main__":
    unittest.main()
