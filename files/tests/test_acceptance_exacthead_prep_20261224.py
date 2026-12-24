"""Acceptance plus exact-head prep: provenance stamp, receipts writer.

The final acceptance gate fails closed when an Arbiter final carries
no odds provenance and when no delivery_receipts.json proves the
correction on Telegram, WhatsApp and main with Feeling Lucky last
on WhatsApp only. These tests pin the producers that stamp and
write those records honestly. Nothing is invented: retrieval time
is carried only when acquisition recorded it, and the snapshot
identity is the frozen bucket hash that covers the exact odds.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card as ac
import arbiter_live as live
import arbiter_producers as producers

NOW = 1797762000


def packet(**fixture_over):
    fixture = {
        "event_id": "sr:1", "kickoff": "2026-12-20T15:00:00+01:00",
        "home": "Home FC", "away": "Away FC",
        "evidence_ids": ["ev1"],
        "raw_markets": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"outcome": "Over", "odds": 2.10},
                          {"outcome": "Under", "odds": 1.70}]},
        ]}
    fixture.update(fixture_over)
    return ac.make_bucket_packet(
        [fixture], "2026-12-20T06:00:00+01:00")


def card(p, engine):
    return {
        "engine": engine, "event_id": "sr:1",
        "bucket_hash": p["bucket_hash"], "decision": "pick",
        "leg": {"market_name": "Over/Under", "specifier": "total=2.5",
                "outcome": "Over"},
        "odds": 2.10, "probability": 0.55,
        "rationale": "Both teams score often at this venue.",
        "coverage": {"form": 0.9},
        "gates": {"identity": True, "fresh_audit": True},
        "market_manifest": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "disposition": "priced_selectable", "reason": "story"}],
        "core": {
            "engine_version": "live-1", "odds_age_s": 60,
            "raw_probability": 0.56, "story_code": "goals",
            "story_alignment": 0.9, "coherence": 0.9,
            "honesty_prior": 0.9, "pick_stable": True,
            "evidence_ids": ["ev1"],
            "audit": {"status": "SUPPORTED", "ts": NOW - 60},
            "lower_bound_ev": 0.02, "slip_score": 80},
    }


def run(p):
    return live.run_live({
        "packet": p,
        "goat_cards": [card(p, "goat")],
        "oracle_cards": [card(p, "oracle")],
        "now_ts": NOW, "booking_ts": NOW,
        "board_id": "2026-12-20-live"})


class OddsProvenanceStamp(unittest.TestCase):
    def test_final_pick_carries_bucket_snapshot_identity(self):
        p = packet()
        final = run(p)["fixtures"][0]["final_pick"]
        self.assertEqual(final["odds_snapshot_id"],
                         "bucket:" + p["bucket_hash"])
        self.assertEqual(final["odds_source"], "frozen_bucket")
        self.assertNotIn("odds_retrieved_at", final)

    def test_retrieval_time_carried_when_bucket_recorded_it(self):
        p = packet(odds_retrieved_at="2026-12-20T05:58:00+01:00",
                   odds_snapshot_id="snap-123",
                   odds_source="bookie:event")
        final = run(p)["fixtures"][0]["final_pick"]
        self.assertEqual(final["odds_retrieved_at"],
                         "2026-12-20T05:58:00+01:00")
        self.assertEqual(final["odds_snapshot_id"], "snap-123")
        self.assertEqual(final["odds_source"], "bookie:event")

    def test_build_bucket_carries_provenance_into_fixture(self):
        event = {
            "eventId": "sr:9", "home": "Home FC", "away": "Away FC",
            "kickoff_wat": "2026-12-20T15:00:00+01:00",
            "league": "Test League",
            "odds": {"retrieved_at": "2026-12-20T05:57:00+01:00",
                     "source": "bookie:event",
                     "markets": [{
                         "id": "1", "name": "Over/Under",
                         "specifier": "total=2.5",
                         "outcomes": {"Over": 2.10, "Under": 1.70}}]},
        }
        verdict = {"eventId": "sr:9",
                   "odds_snapshot_id": "snap-999",
                   "odds_retrieved_at": "2026-12-20T05:56:00+01:00"}
        built = producers.build_bucket(
            [event], [verdict], "2026-12-20T06:00:00+01:00")
        fixture = built["fixtures"][0]
        self.assertEqual(fixture["odds_snapshot_id"], "snap-999")
        self.assertEqual(fixture["odds_retrieved_at"],
                         "2026-12-20T05:57:00+01:00")
        self.assertEqual(fixture["odds_source"], "bookie:event")
        self.assertEqual(
            fixture["verdict"]["odds_snapshot_id"], "snap-999")


class DeliveryReceiptsWriter(unittest.TestCase):
    def setUp(self):
        import delivery_receipts
        self.mod = delivery_receipts
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name,
                                 "delivery_receipts.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _board(self):
        self.mod.declare_correction(
            self.path, correction_id="corr-1",
            prior_withheld_message_id=205,
            cancelled_codes=["CANCELLED1"])
        for channel in ("telegram", "whatsapp", "main"):
            self.mod.record_receipt(
                self.path, channel=channel, kind="correction",
                correction_id="corr-1",
                text="This correction supersedes withheld "
                     "message 205. Cancelled codes are do not use.",
                message_id="%s-1" % channel,
                supersedes_message_id=205
                if channel == "telegram" else None)

    def test_writer_reader_round_trip_gate_shape(self):
        self._board()
        lucky = self.mod.record_receipt(
            self.path, channel="whatsapp", kind="feeling_lucky",
            correction_id="corr-1", text="Feeling Lucky sent.")
        doc = self.mod.load_delivery_receipts(self.path)
        self.assertEqual(doc["correction_id"], "corr-1")
        self.assertEqual(doc["prior_withheld_message_id"], 205)
        self.assertEqual(doc["cancelled_codes"], ["CANCELLED1"])
        sent = [r for r in doc["receipts"] if r["status"] == "sent"]
        self.assertEqual(len(sent), 4)
        sequences = [r["sequence"] for r in sent]
        self.assertEqual(sequences, sorted(sequences))
        self.assertEqual(lucky["sequence"], max(sequences))
        self.assertNotIn("code", lucky)

    def test_exact_duplicate_is_idempotent_conflict_refused(self):
        self._board()
        again = self.mod.record_receipt(
            self.path, channel="telegram", kind="correction",
            correction_id="corr-1",
            text="This correction supersedes withheld "
                 "message 205. Cancelled codes are do not use.",
            message_id="telegram-1", supersedes_message_id=205)
        doc = self.mod.load_delivery_receipts(self.path)
        self.assertEqual(len(doc["receipts"]), 3)
        self.assertEqual(again["message_id"], "telegram-1")
        with self.assertRaises(ValueError):
            self.mod.record_receipt(
                self.path, channel="telegram", kind="correction",
                correction_id="corr-1", text="different text",
                message_id="telegram-2")

    def test_feeling_lucky_whatsapp_once_and_last(self):
        with self.assertRaises(ValueError):
            self.mod.record_receipt(
                self.path, channel="whatsapp",
                kind="feeling_lucky", text="too early")
        self._board()
        with self.assertRaises(ValueError):
            self.mod.record_receipt(
                self.path, channel="telegram",
                kind="feeling_lucky", text="wrong channel")
        self.mod.record_receipt(
            self.path, channel="whatsapp", kind="feeling_lucky",
            text="Feeling Lucky sent.")
        with self.assertRaises(ValueError):
            self.mod.record_receipt(
                self.path, channel="whatsapp",
                kind="feeling_lucky", text="again")

    def test_reader_missing_and_corrupt(self):
        self.assertIsNone(
            self.mod.load_delivery_receipts(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        with self.assertRaises(ValueError):
            self.mod.load_delivery_receipts(self.path)


if __name__ == "__main__":
    unittest.main()
