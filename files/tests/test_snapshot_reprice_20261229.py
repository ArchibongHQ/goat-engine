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
    return {
        "verdict": "SELECTION",
        "event_id": event_id,
        "market": "Total Goals",
        "specifier": specifier,
        "outcome": "Over",
        "odds": 1.80,
        "needs_odds_refresh": True,
        "odds_snapshot_carried": True,
        "arbiter": {
            "odds_snapshot_id": "bucket:old",
            "final": {"odds": 1.80},
            "cover_stamp": {"snapshot_id": "bucket:old"},
        },
        "leg": {"odds": 1.80},
    }


PRICES = {("sr:match:1", "Total Goals", "2.5", "Over"): 1.95}


class SnapshotRepriceTest(unittest.TestCase):
    def test_stamps_every_surface_with_one_snapshot(self):
        rows, report = reprice_board_snapshot(
            [verdict(), {"verdict": "NO_BET"}], SNAPSHOT, PRICES, NOW)
        row = rows[0]
        self.assertEqual(row["odds"], 1.95)
        self.assertEqual(
            row["odds_snapshot_id"], "snap-2026-12-29-0600")
        self.assertEqual(
            row["odds_check"]["snapshot_id"],
            "snap-2026-12-29-0600")
        self.assertEqual(
            row["odds_check"]["checked_at"], "2026-12-29T06:00:00Z")
        self.assertEqual(
            row["arbiter"]["odds_snapshot_id"],
            "snap-2026-12-29-0600")
        self.assertEqual(
            row["arbiter"]["final"]["odds_snapshot_id"],
            "snap-2026-12-29-0600")
        self.assertEqual(
            row["arbiter"]["cover_stamp"]["snapshot_id"],
            "snap-2026-12-29-0600")
        self.assertEqual(
            row["leg"]["odds_snapshot_id"], "snap-2026-12-29-0600")
        self.assertEqual(row["leg"]["odds"], 1.95)
        self.assertNotIn("needs_odds_refresh", row)
        self.assertNotIn("odds_snapshot_carried", row)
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
