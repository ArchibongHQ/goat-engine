"""Live wiring tests: packet and cards to Arbiter record and slips.

Live must-pick. Missing core evidence is named and lowers slip
eligibility. Arbiter still chooses GOAT or Oracle. Nothing invented.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card as ac
import arbiter_live as live
import consumption_ledger as ledger
import stage_run_chain

NOW = 1797762000  # 2026-12-20 09:00 WAT
BOOK = NOW


def packet():
    return ac.make_bucket_packet([{
        "event_id": "sr:1", "kickoff": "2026-12-20T15:00:00+01:00",
        "home": "Home FC", "away": "Away FC",
        "evidence_ids": ["ev1", "ev2"],
        "raw_markets": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"outcome": "Over", "odds": 2.10},
                          {"outcome": "Under", "odds": 1.70}]},
            {"market_name": "Both Teams To Score", "specifier": "",
             "outcomes": [{"outcome": "Yes", "odds": 1.85},
                          {"outcome": "No", "odds": 1.90}]},
        ]}], "2026-12-20T06:00:00+01:00")


def core(**over):
    out = {
        "engine_version": "live-1", "odds_age_s": 60,
        "raw_probability": 0.56, "story_code": "goals",
        "story_alignment": 0.9, "coherence": 0.9,
        "honesty_prior": 0.9, "pick_stable": True,
        "evidence_ids": ["ev1"],
        "audit": {"status": "SUPPORTED", "ts": NOW - 60},
        "lower_bound_ev": 0.02, "slip_score": 80,
    }
    out.update(over)
    return out


def card(p, engine="goat", **over):
    out = {
        "engine": engine, "event_id": "sr:1",
        "bucket_hash": p["bucket_hash"], "decision": "pick",
        "leg": {"market_name": "Over/Under", "specifier": "total=2.5",
                "outcome": "Over"},
        "odds": 2.10, "probability": 0.55,
        "rationale": "Both teams score often and concede often at this venue.",
        "coverage": {"form": 0.9, "lineups": 0.5},
        "gates": {"identity": True, "fresh_audit": True},
        "market_manifest": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "disposition": "priced_selectable", "reason": "story aligned"},
            {"market_name": "Both Teams To Score", "specifier": "",
             "disposition": "priced_not_selected", "reason": "weaker story fit"},
        ],
        "core": core(),
    }
    out.update(over)
    return out


def bundle(p=None, goat=None, oracle=None):
    p = p or packet()
    return {
        "packet": p,
        "goat_cards": [goat or card(p, "goat")],
        "oracle_cards": [oracle or card(p, "oracle")],
        "now_ts": NOW, "booking_ts": BOOK,
        "board_id": "2026-12-20-live",
    }


class LiveWiring(unittest.TestCase):
    def test_agreement_to_final_pick_slips_manifest_live(self):
        out = live.run_live(bundle())
        self.assertEqual(out["mode"], "live")
        self.assertTrue(out["booking_allowed"])
        self.assertEqual(out["summary"]["chosen"], 1)
        self.assertEqual(out["summary"]["agreements"], 1)
        present = out["summary"]["judge_present_class_census"]
        self.assertEqual(
            present["schema"],
            "arbiter-judge-present-class-census-v2")
        self.assertEqual(present["records"], 1)
        self.assertEqual(present["unknown"], 0)
        self.assertEqual(present["caller_record_scope_required"],
                         "every_board_record")
        rec = out["fixtures"][0]
        self.assertEqual(rec["record"]["path"], "agreement")
        self.assertEqual(rec["presentation"]["chosen"], "goat")
        self.assertIn("Both engines agree", rec["presentation"]["one_line"])
        self.assertEqual(rec["final_pick"]["source"], "arbiter_final")
        self.assertEqual(rec["final_pick"]["market"], "Over/Under")
        self.assertIn("verified", rec["final_pick"]["tags"])
        self.assertTrue(any(s["legs"] for s in out["slips"]))
        self.assertEqual(out["booking"]["status"], "ready")
        self.assertEqual(out["booking"]["codes"], [])
        self.assertEqual(
            out["booking"]["manifest"]["manifest_hash_kind"],
            "sha256_fingerprint_not_signature")
        self.assertTrue(all(not p["booked"] for p in out["engine_picks"]))
        self.assertIsNone(out["scored_rows"][0]["arbiter"]["result"])

    def test_missing_core_evidence_fails_closed_named(self):
        p = packet()
        goat = card(p, "goat")
        goat["core"] = {"engine_version": "live-1"}
        out = live.run_live(bundle(p, goat=goat))
        rec = out["fixtures"][0]
        self.assertIn("audit_not_supported", rec["record"]["gate_failures"]["a"])
        self.assertTrue(any("evidence" in f
                            for f in rec["record"]["gate_failures"]["a"]))
        self.assertEqual(out["summary"]["chosen"], 1)  # Oracle still stands
        self.assertEqual(rec["presentation"]["chosen"], "oracle")

    def test_oracle_raw_card_secret_stripped(self):
        p = packet()
        oracle = card(p, "oracle")
        oracle.update({"api_key": "must-not-travel", "extra": "drop"})
        out = live.run_live(bundle(p, oracle=oracle))
        self.assertNotIn("must-not-travel", str(out))
        self.assertNotIn("extra", str(out["fixtures"][0]["oracle_card"]))

    def test_hash_mismatch_and_missing_card_not_arbitrated(self):
        p = packet()
        bad = copy.deepcopy(bundle(p))
        bad["packet"]["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.9
        with self.assertRaises(ac.CardError):
            live.run_live(bad)
        missing = bundle(p)
        missing["oracle_cards"] = []
        with self.assertRaisesRegex(ValueError, "oracle card missing"):
            live.run_live(missing)

    def test_no_bet_split_pick_stands_must_pick(self):
        p = packet()
        oracle = card(p, "oracle", decision="no_bet", leg=None,
                      odds=None, probability=None, no_bet_reason="thin_data")
        out = live.run_live(bundle(p, oracle=oracle))
        rec = out["fixtures"][0]
        self.assertEqual(rec["record"]["chosen"], "a")
        self.assertEqual(rec["record"]["taxonomy"], "no_bet_vs_pick")
        self.assertEqual(rec["presentation"]["chosen"], "goat")
        self.assertEqual(out["summary"]["chosen"], 1)
        self.assertEqual(out["summary"]["producer_faults"], 0)

    def test_stage_chain_and_ledger_classify_live_modules(self):
        for name in ("arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
                     "arbiter_booking.py", "karpathy_audit.py",
                     "arbiter_live.py", "arbiter_producer.py", "arbiter_config.json"):
            self.assertIn(name, stage_run_chain.STAGE_FILES)
        for name in ("arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
                     "arbiter_booking.py", "arbiter_live.py",
                     "arbiter_producer.py"):
            self.assertIn(name, ledger.PRICING_FILES)
        self.assertEqual(ledger.unexplained(ledger.build_ledger()), [])


def board_bundle(count=3):
    template = packet()["fixtures"][0]
    fixtures = []
    for i in range(1, count + 1):
        fixture = copy.deepcopy(template)
        fixture["event_id"] = "sr:%d" % i
        fixture["home"] = "Home %d FC" % i
        fixture["away"] = "Away %d FC" % i
        fixtures.append(fixture)
    p = ac.make_bucket_packet(fixtures, "2026-12-20T06:00:00+01:00")
    return {
        "packet": p,
        "goat_cards": [card(p, "goat", event_id="sr:%d" % i)
                       for i in range(1, count + 1)],
        "oracle_cards": [card(p, "oracle", event_id="sr:%d" % i)
                         for i in range(1, count + 1)],
        "now_ts": NOW, "booking_ts": BOOK,
        "board_id": "2026-12-20-live-board",
    }


class VerifyOncePerBoard(unittest.TestCase):
    """The whole packet is hashed at the start and end of one live
    run, never once per fixture per card. A tampered packet
    refuses exactly as before, tampering with the original after
    the first verify cannot change the picks, and mutation inside
    the run still refuses before anything is returned."""

    def _counting_verify(self):
        calls = []
        original = ac.verify_bucket_packet

        def counting(pkt):
            calls.append(pkt["bucket_hash"])
            return original(pkt)

        ac.verify_bucket_packet = counting
        return calls, original

    def test_board_hashes_packet_twice_not_per_fixture(self):
        for count in (1, 4):
            calls, original = self._counting_verify()
            try:
                b = board_bundle(count)
                before = copy.deepcopy(b)
                out = live.run_live(b)
            finally:
                ac.verify_bucket_packet = original
            self.assertEqual(len(calls), 2)
            self.assertEqual(out["summary"]["fixtures"], count)
            self.assertEqual(out["summary"]["chosen"], count)
            self.assertEqual(b, before)

    def test_tampered_packet_refuses_before_any_card(self):
        b = board_bundle(2)
        b["packet"]["fixtures"][0]["raw_markets"][0]["outcomes"][0][
            "odds"] = 9.9
        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            live.run_live(b)

    def _run_with_validate_hook(self, b, hook):
        original = ac.validate_card
        state = {"done": False}

        def hooked(card_, packet_, engine, verified=None):
            if not state["done"]:
                state["done"] = True
                hook(packet_)
            return original(card_, packet_, engine, verified=verified)

        ac.validate_card = hooked
        try:
            return live.run_live(b)
        finally:
            ac.validate_card = original

    def test_tamper_after_first_verify_cannot_change_picks(self):
        b = board_bundle(2)
        clean = live.run_live(copy.deepcopy(b))

        def tamper_original(_snapshot):
            # This runs after the snapshot verify, during the first
            # card validation. Mutating the caller's packet here
            # must not reach the picks or the output.
            b["packet"]["fixtures"][0]["raw_markets"][0]["outcomes"][0][
                "odds"] = 9.9
            b["packet"]["fixtures"][0]["home"] = "Tampered FC"

        out = self._run_with_validate_hook(b, tamper_original)
        self.assertEqual(out, clean)
        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            ac.verify_bucket_packet(b["packet"])

    def test_mutation_inside_run_refuses_and_returns_nothing(self):
        b = board_bundle(2)

        def mutate_snapshot(snapshot):
            snapshot["fixtures"][0]["home"] = "Tampered FC"

        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            self._run_with_validate_hook(b, mutate_snapshot)

    def test_wrong_digest_missing_fields_and_empty_board(self):
        wrong = board_bundle(1)
        wrong["packet"]["bucket_hash"] = "0" * 64
        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            live.run_live(wrong)
        with self.assertRaisesRegex(ac.CardError, "schema or universe"):
            live.run_live({"packet": {}, "goat_cards": [],
                           "oracle_cards": [], "now_ts": NOW})
        missing = board_bundle(1)
        del missing["packet"]["fixtures"]
        with self.assertRaises(ac.CardError):
            live.run_live(missing)
        body = {"schema": ac.SCHEMA, "universe": ac.UNIVERSE,
                "created_at": "2026-12-20T06:00:00+01:00",
                "fixtures": []}
        empty_packet = dict(body, bucket_hash=ac.bucket_hash(body),
                            fixture_ids=[])
        calls, original = self._counting_verify()
        try:
            out = live.run_live({
                "packet": empty_packet, "goat_cards": [],
                "oracle_cards": [], "now_ts": NOW,
                "booking_ts": BOOK, "board_id": "empty-board"})
        finally:
            ac.verify_bucket_packet = original
        self.assertEqual(len(calls), 2)
        self.assertEqual(out["summary"]["fixtures"], 0)
        self.assertEqual(out["summary"]["chosen"], 0)
        self.assertEqual(out["final_picks"], [])

    def test_swapped_or_forged_snapshot_refuses(self):
        p = packet()
        other_snapshot = ac.verified_bucket_snapshot(packet())
        with self.assertRaisesRegex(ac.CardError, "does not match"):
            live._cards_by_event([card(p, "goat")], "goat", p,
                                 other_snapshot)
        with self.assertRaisesRegex(ac.CardError, "does not match"):
            live._cards_by_event([card(p, "goat")], "goat", p, object())


if __name__ == "__main__":
    unittest.main()
