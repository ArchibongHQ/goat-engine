import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card as ac


def packet():
    return ac.make_bucket_packet([{
        "event_id": "sr:1", "kickoff": "2026-12-20T15:00:00+01:00",
        "home": "Home FC", "away": "Away FC",
        "raw_markets": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"outcome": "Over", "odds": 2.10},
                          {"outcome": "Under", "odds": 1.70}]},
            {"market_name": "Both Teams To Score", "specifier": "",
             "outcomes": [{"outcome": "Yes", "odds": 1.85},
                          {"outcome": "No", "odds": 1.90}]},
        ]}], "2026-12-20T06:00:00+01:00")


def card(p, engine="goat", outcome="Over", odds=2.10, prob=0.55):
    return {
        "engine": engine, "event_id": "sr:1", "bucket_hash": p["bucket_hash"],
        "decision": "pick",
        "leg": {"market_name": "Over/Under", "specifier": "total=2.5",
                "outcome": outcome},
        "odds": odds, "probability": prob,
        "rationale": "Both teams score often and concede often at this venue.",
        "coverage": {"form": 0.9, "lineups": 0.5},
        "gates": {"identity": True, "fresh_audit": True},
        "market_manifest": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "disposition": "priced_selectable", "reason": "story aligned"},
            {"market_name": "Both Teams To Score", "specifier": "",
             "disposition": "priced_not_selected", "reason": "weaker story fit"},
        ]}


class BucketAndCard(unittest.TestCase):
    def test_hash_freezes_universe_and_raw_data(self):
        p = packet()
        ac.verify_bucket_packet(p)
        tampered = copy.deepcopy(p)
        tampered["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.99
        with self.assertRaises(ac.CardError):
            ac.verify_bucket_packet(tampered)

    def test_valid_card_cleaned(self):
        p = packet()
        clean = ac.validate_card(card(p), p, "goat")
        self.assertEqual(clean["leg"]["outcome"], "Over")

    def test_hash_mismatch_not_arbitrated(self):
        p = packet()
        c = card(p)
        c["bucket_hash"] = "0" * 64
        with self.assertRaisesRegex(ac.CardError, "bucket_hash"):
            ac.validate_card(c, p, "goat")

    def test_manifest_must_cover_every_raw_market(self):
        p = packet()
        c = card(p)
        c["market_manifest"] = c["market_manifest"][:1]
        with self.assertRaisesRegex(ac.CardError, "every raw market"):
            ac.validate_card(c, p, "goat")

    def test_banned_under_and_odds_mismatch_rejected(self):
        p = packet()
        with self.assertRaisesRegex(ac.CardError, "banned direction"):
            ac.validate_card(card(p, outcome="Under", odds=1.70), p, "goat")
        with self.assertRaisesRegex(ac.CardError, "frozen raw odds"):
            ac.validate_card(card(p, odds=2.50), p, "goat")

    def test_oracle_adapter_untrusted_and_secret_stripped(self):
        p = packet()
        raw = card(p, engine="oracle")
        raw.update({"api_key": "should-not-travel", "extra": "drop me"})
        clean = ac.adapt_oracle_card(raw, p)
        self.assertNotIn("api_key", clean)
        self.assertNotIn("extra", clean)
        self.assertEqual(clean["engine"], "oracle")

    def test_no_bet_needs_reason_and_no_leg(self):
        p = packet()
        c = card(p)
        c.update(decision="no_bet", leg=None, no_bet_reason="thin_data")
        self.assertEqual(ac.validate_card(c, p, "goat")["decision"], "no_bet")


class VerifiedSnapshot(unittest.TestCase):
    def test_snapshot_is_private_copy_verified_once(self):
        p = packet()
        snap = ac.verified_bucket_snapshot(p)
        self.assertIsNot(snap.packet, p)
        self.assertEqual(snap.bucket_hash, p["bucket_hash"])
        # Tampering with the original after the snapshot cannot
        # change what the snapshot holds or what validates.
        p["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.99
        self.assertEqual(
            snap.packet["fixtures"][0]["raw_markets"][0]
            ["outcomes"][0]["odds"], 2.10)
        clean = ac.validate_card(card(snap.packet), snap.packet,
                                 "goat", verified=snap)
        self.assertEqual(clean["leg"]["outcome"], "Over")
        # The tampered original still refuses on its own.
        with self.assertRaisesRegex(ac.CardError, "bucket hash mismatch"):
            ac.verify_bucket_packet(p)

    def test_tampered_wrong_digest_and_missing_fields_refuse(self):
        p = packet()
        tampered = copy.deepcopy(p)
        tampered["fixtures"][0]["home"] = "Other FC"
        with self.assertRaisesRegex(ac.CardError, "bucket hash mismatch"):
            ac.verified_bucket_snapshot(tampered)
        wrong = copy.deepcopy(p)
        wrong["bucket_hash"] = "0" * 64
        with self.assertRaisesRegex(ac.CardError, "bucket hash mismatch"):
            ac.verified_bucket_snapshot(wrong)
        with self.assertRaisesRegex(ac.CardError, "schema or universe"):
            ac.verified_bucket_snapshot({})
        missing = copy.deepcopy(p)
        del missing["fixtures"]
        with self.assertRaises(ac.CardError):
            ac.verified_bucket_snapshot(missing)

    def test_snapshot_cannot_be_forged_or_swapped(self):
        p = packet()
        with self.assertRaisesRegex(ac.CardError,
                                    "verified_bucket_snapshot"):
            ac.VerifiedBucketPacket(p)
        snap = ac.verified_bucket_snapshot(p)
        other = packet()
        with self.assertRaisesRegex(ac.CardError, "does not match"):
            ac.validate_card(card(other), other, "goat", verified=snap)
        with self.assertRaisesRegex(ac.CardError, "does not match"):
            ac.validate_card(card(snap.packet), snap.packet, "goat",
                             verified=object())


class PresentationAndScoring(unittest.TestCase):
    def test_agreement_badge_bold_final_tabs(self):
        p = packet()
        g = ac.validate_card(card(p), p, "goat")
        o = ac.validate_card(card(p, engine="oracle"), p, "oracle")
        view = ac.render_presentation(g, o, "goat", "Both engines read the same story.")
        self.assertTrue(view["one_line"].startswith("**Final:"))
        self.assertIn("Both engines agree", view["one_line"])
        self.assertEqual(set(view["tabs"]), {"arbiter", "goat", "oracle"})
        self.assertIn("<details>", view["markdown"])

    def test_scored_card_metrics_regret_clv(self):
        arm = lambda prob, odds, close, result: {
            "probability": prob, "odds": odds, "closing_odds": close, "result": result}
        rows = [
            {"event_id": "1", "taxonomy": "different_family",
             "market_family": "goals", "cost": 0.01,
             "goat": arm(0.6, 2.0, 1.9, "win"), "oracle": arm(0.5, 2.2, 2.2, "loss"),
             "arbiter": arm(0.6, 2.0, 1.9, "win"), "fair": arm(0.52, 2.0, 1.9, "win")},
            {"event_id": "2", "taxonomy": "no_bet_vs_pick",
             "market_family": "goals", "cost": 0.03,
             "goat": arm(0.7, 1.6, 1.6, "loss"), "oracle": arm(0.55, 2.0, 1.8, "win"),
             "arbiter": arm(0.7, 1.6, 1.6, "loss"), "fair": arm(0.6, 1.6, 1.6, "loss")},
            {"event_id": "3", "taxonomy": "no_bet_vs_pick",
             "market_family": "btts", "cost": 0.0,
             "goat": None, "oracle": arm(0.5, 2.0, 2.0, "win"),
             "arbiter": None, "fair": arm(0.5, 2.0, 2.0, "win")},
        ]
        scored = ac.score_day(rows)
        self.assertEqual(scored["arms"]["arbiter"]["decided"], 2)
        self.assertAlmostEqual(scored["arms"]["arbiter"]["hit_rate"], 0.5)
        self.assertIsNotNone(scored["arms"]["goat"]["brier"])
        self.assertIsNotNone(scored["arms"]["goat"]["log_loss"])
        self.assertEqual(scored["arms"]["goat"]["clv_coverage"], 1.0)
        self.assertEqual(scored["arbiter_regret"], 2)
        self.assertEqual(scored["reject_both_counterfactual_wins"], 1)
        self.assertEqual(scored["chosen_beats_rejected"], 1)
        self.assertAlmostEqual(scored["cost_per_fixture"], 0.04 / 3)
        self.assertTrue(scored["findings"])
        self.assertIn("goals", scored["slices"]["market_family"])


if __name__ == "__main__":
    unittest.main()
