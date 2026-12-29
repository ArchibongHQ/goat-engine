"""R32 snapshot reprice prep: one snapshot prices all, or none."""

import copy
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

from snapshot_reprice import (  # noqa: E402
    SnapshotRepriceError, reprice_board_snapshot)

NOW = "2026-12-29T06:30:00Z"
SNAPSHOT = {
    "snapshot_id": "snap-2026-12-29-0600",
    "captured_at": "2026-12-29T06:00:00Z",
    "source": "sportybet_nigeria",
}


def verdict(event_id="sr:match:1", specifier="2.5"):
    """A selection in the recorded verdict shape."""
    return {
        "verdict": "SELECTION",
        "eventId": event_id,
        "market": "Total Goals",
        "specifier": specifier,
        "outcome": "Over",
        "odds": 1.80,
        "raw_prob": 60.0,
        "implied_prob": 55.6,
        "c_hat": 60.0,
        "ev_value": 8.0,
        "value_edge": 4.4,
        "raw_edge": 4.4,
        "needs_odds_refresh": True,
        "odds_snapshot_carried": True,
        "odds_check": {"checked": True, "book_odds": 1.80,
                       "story_odds": 1.80},
        "bookAs": {"market_id": "18", "market_name": "Total Goals",
                   "selection_desc": "Over", "specifier": "2.5"},
        "arbiter": {
            "odds_snapshot_id": "bucket:old",
            "final_pick": {"odds": 1.80},
        },
        "double_chance_cover": {"snapshot_id": "bucket:old",
                                "odds": 1.80},
        "priced_legs": [
            {"market": "Total Goals", "specifier": "2.5",
             "outcome": "Over", "odds": 1.80},
            {"market": "Total Goals", "specifier": "3.5",
             "outcome": "Over", "odds": 2.40},
        ],
        "rationale": "Arbiter final: Total Goals Over at odds 1.80.",
    }


PRICES = {("sr:match:1", "Total Goals", "2.5", "Over"): 1.95}


class SnapshotRepriceTest(unittest.TestCase):
    def test_stamps_every_recorded_surface_with_one_snapshot(self):
        rows, report = reprice_board_snapshot(
            [verdict(), {"verdict": "NO_BET"}], SNAPSHOT, PRICES, NOW)
        row = rows[0]
        self.assertEqual(row["odds"], 1.95)
        self.assertEqual(
            row["odds_snapshot_id"], "snap-2026-12-29-0600")
        self.assertEqual(row["odds_retrieved_at"],
                         "2026-12-29T06:00:00Z")
        self.assertEqual(row["odds_age_hours"], 0.5)
        check = row["odds_check"]
        self.assertEqual(check["snapshot_id"],
                         "snap-2026-12-29-0600")
        self.assertEqual(check["checked_at"], "2026-12-29T06:00:00Z")
        self.assertTrue(check["checked"])
        self.assertEqual(check["book_odds"], 1.95)
        self.assertEqual(check["market"], "Total Goals")
        self.assertEqual(check["outcome"], "Over")
        self.assertTrue(check["match"])
        self.assertEqual(check["odds_source"], "sportybet_nigeria")
        arbiter = row["arbiter"]
        self.assertEqual(arbiter["odds_snapshot_id"],
                         "snap-2026-12-29-0600")
        self.assertEqual(arbiter["built_odds"], 1.80)
        self.assertEqual(arbiter["refreshed_odds"], 1.95)
        final = arbiter["final_pick"]
        self.assertEqual(final["odds"], 1.95)
        self.assertEqual(final["odds_snapshot_id"],
                         "snap-2026-12-29-0600")
        cover = row["double_chance_cover"]
        self.assertEqual(cover["snapshot_id"],
                         "snap-2026-12-29-0600")
        self.assertEqual(cover["odds"], 1.95)
        record = row["arbiter_odds_refresh"]
        self.assertEqual(record["built_odds"], 1.80)
        self.assertEqual(record["refreshed_odds"], 1.95)
        self.assertEqual(record["snapshot_id"],
                         "snap-2026-12-29-0600")
        self.assertEqual(
            record["exact_identity_copies_synced"], 1)
        self.assertEqual(row["priced_legs"][0]["odds"], 1.95)
        self.assertEqual(
            row["priced_legs"][0]["odds_snapshot_id"],
            "snap-2026-12-29-0600")
        self.assertEqual(row["priced_legs"][1]["odds"], 2.40)
        self.assertIn("at odds 1.95", row["rationale"])
        self.assertNotIn("needs_odds_refresh", row)
        self.assertNotIn("odds_snapshot_carried", row)
        self.assertEqual(report["selections_repriced"], 1)

    def test_derived_values_move_with_the_price(self):
        rows, _report = reprice_board_snapshot(
            [verdict()], SNAPSHOT, PRICES, NOW)
        row = rows[0]
        # Implied scales by the odds move, keeping its de-vig
        # ratio: 55.6 * 1.80 / 1.95.
        self.assertAlmostEqual(row["implied_prob"], 51.3231, places=3)
        # EV restamps on c_hat at the new price.
        self.assertEqual(row["ev_value"],
                         round(row["c_hat"] * 1.95 - 100.0, 1))
        self.assertEqual(row["ev_printed_pts"], row["ev_value"])
        self.assertNotEqual(row["ev_value"], 8.0)
        self.assertAlmostEqual(
            row["raw_edge"],
            round(row["raw_prob"] - row["implied_prob"], 4),
            places=3)
        self.assertEqual(row["claimed_raw_edge_pts"],
                         row["raw_edge"])
        self.assertNotAlmostEqual(row["value_edge"], 4.4, places=3)

    def test_supplied_implied_and_devig_method_are_used(self):
        prices = {("sr:match:1", "Total Goals", "2.5", "Over"): {
            "odds": 1.95, "implied_prob": 50.0,
            "devig_method": "proportional_refresh"}}
        rows, _report = reprice_board_snapshot(
            [verdict()], SNAPSHOT, prices, NOW)
        row = rows[0]
        self.assertEqual(row["implied_prob"], 50.0)
        self.assertEqual(row["p_fair_live"], 0.5)
        self.assertEqual(row["devig_method_live"],
                         "proportional_refresh")

    def test_event_id_fallback_and_conflict(self):
        row = verdict()
        row["event_id"] = row.pop("eventId")
        rows, _report = reprice_board_snapshot(
            [row], SNAPSHOT, PRICES, NOW)
        self.assertEqual(rows[0]["odds"], 1.95)
        conflict = verdict()
        conflict["event_id"] = "sr:match:other"
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot([conflict], SNAPSHOT, PRICES, NOW)
        self.assertIn("identity_event_conflict",
                      str(caught.exception))

    def test_empty_identity_never_matches_an_empty_price_key(self):
        row = {"verdict": "SELECTION", "odds": 1.80}
        prices = {("", "", None, ""): 2.50, ("", "", "", ""): 2.50}
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot([row], SNAPSHOT, prices, NOW)
        self.assertIn("identity_incomplete", str(caught.exception))

    def test_unhashable_specifier_refuses_by_name(self):
        row = verdict(specifier=["2.5"])
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot([row], SNAPSHOT, PRICES, NOW)
        self.assertIn("identity_incomplete", str(caught.exception))
        self.assertIn("specifier", str(caught.exception))

    def test_derived_claims_without_inputs_refuse(self):
        row = verdict()
        for field in ("c_hat", "raw_prob"):
            row.pop(field)
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot([row], SNAPSHOT, PRICES, NOW)
        self.assertIn("derived_inputs_missing",
                      str(caught.exception))

    def test_edge_claims_without_raw_prob_refuse(self):
        # Review probe: c_hat alone restamps EV and implied scales,
        # but coherence returns early without raw_prob, so both
        # edges would ship stale beside the new price. A supplied
        # implied does not cure that; the edge restamp itself
        # needs raw_prob.
        for prices in (
                PRICES,
                {("sr:match:1", "Total Goals", "2.5", "Over"): {
                    "odds": 1.95, "implied_prob": 50.0,
                    "devig_method": "proportional_refresh"}}):
            row = verdict()
            row.pop("raw_prob")
            before = copy.deepcopy(row)
            with self.assertRaises(SnapshotRepriceError) as caught:
                reprice_board_snapshot([row], SNAPSHOT, prices, NOW)
            self.assertIn("derived_inputs_missing",
                          str(caught.exception))
            self.assertIn("raw_prob", str(caught.exception))
            self.assertEqual(row, before)

    def test_implied_claim_without_built_odds_refuses(self):
        # Review probe: with no built odds and no supplied
        # implied, the recorded implied cannot scale to the new
        # price, so it and both edges would describe the old
        # price beside the new snapshot.
        for built in (None, 0.95, "1.80"):
            row = verdict()
            if built is None:
                row.pop("odds")
            else:
                row["odds"] = built
            before = copy.deepcopy(row)
            with self.assertRaises(SnapshotRepriceError) as caught:
                reprice_board_snapshot(
                    [row], SNAPSHOT, PRICES, NOW)
            self.assertIn("derived_inputs_missing",
                          str(caught.exception))
            self.assertIn("built odds", str(caught.exception))
            self.assertEqual(row, before)

    def test_supplied_implied_cures_missing_built_odds(self):
        row = verdict()
        row.pop("odds")
        prices = {("sr:match:1", "Total Goals", "2.5", "Over"): {
            "odds": 1.95, "implied_prob": 50.0,
            "devig_method": "proportional_refresh"}}
        rows, _report = reprice_board_snapshot(
            [row], SNAPSHOT, prices, NOW)
        self.assertEqual(rows[0]["implied_prob"], 50.0)
        self.assertNotAlmostEqual(
            rows[0]["raw_edge"], 4.4, places=3)

    def test_ev_claim_without_c_hat_or_implied_refuses(self):
        # raw_prob alone cannot restamp EV: coherence returns
        # early without an implied probability to normalise on.
        row = verdict()
        for field in ("c_hat", "implied_prob", "value_edge",
                      "raw_edge"):
            row.pop(field)
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot([row], SNAPSHOT, PRICES, NOW)
        self.assertIn("derived_inputs_missing",
                      str(caught.exception))

    def test_no_derived_claims_needs_no_built_odds(self):
        row = verdict()
        for field in ("odds", "raw_prob", "implied_prob", "c_hat",
                      "ev_value", "value_edge", "raw_edge"):
            row.pop(field)
        rows, report = reprice_board_snapshot(
            [row], SNAPSHOT, PRICES, NOW)
        self.assertEqual(rows[0]["odds"], 1.95)
        self.assertEqual(report["selections_repriced"], 1)

    def test_missing_price_refuses_all_and_mutates_nothing(self):
        board = [verdict(), verdict("sr:match:2")]
        before = copy.deepcopy(board)
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot(board, SNAPSHOT, PRICES, NOW)
        self.assertIn("snapshot_price_missing", str(caught.exception))
        self.assertEqual(board, before)

    def test_bucket_id_is_not_a_snapshot(self):
        snapshot = dict(SNAPSHOT, snapshot_id="bucket:abc123")
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot(
                [verdict()], snapshot, PRICES, NOW)
        self.assertIn("bucket_provenance", str(caught.exception))

    def test_snapshot_older_than_60_minutes_refuses(self):
        with self.assertRaises(SnapshotRepriceError) as caught:
            reprice_board_snapshot(
                [verdict()], SNAPSHOT, PRICES,
                "2026-12-29T07:00:01Z")
        self.assertIn("60_minute_window", str(caught.exception))

    def test_exactly_60_minutes_is_inside_the_window(self):
        rows, _report = reprice_board_snapshot(
            [verdict()], SNAPSHOT, PRICES, "2026-12-29T07:00:00Z")
        self.assertEqual(rows[0]["odds"], 1.95)

    def test_specifier_is_part_of_identity(self):
        prices = {("sr:match:1", "Total Goals", "3.5", "Over"): 2.40}
        with self.assertRaises(SnapshotRepriceError):
            reprice_board_snapshot(
                [verdict()], SNAPSHOT, prices, NOW)

    def test_unusable_price_refuses(self):
        for odds in (1.0, 0.95, float("nan"), True, "1.95"):
            prices = {("sr:match:1", "Total Goals", "2.5", "Over"):
                      odds}
            with self.assertRaises(SnapshotRepriceError):
                reprice_board_snapshot(
                    [verdict()], SNAPSHOT, prices, NOW)


if __name__ == "__main__":
    unittest.main()
