"""Shadow wiring tests: packet and cards to Arbiter record and slips.

No live caller, no booking, no codes, no stakes. Missing core evidence
fails closed and is named. Nothing is invented to fill a gap.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card as ac
import arbiter_shadow as shadow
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
        "engine_version": "shadow-1", "odds_age_s": 60,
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
        "board_id": "2026-12-20-shadow",
    }


class ShadowWiring(unittest.TestCase):
    def test_agreement_to_final_pick_slips_manifest_zero_codes(self):
        out = shadow.run_shadow(bundle())
        self.assertEqual(out["mode"], "shadow")
        self.assertFalse(out["booking_allowed"])
        self.assertEqual(out["codes_minted"], 0)
        self.assertEqual(out["summary"]["chosen"], 1)
        self.assertEqual(out["summary"]["agreements"], 1)
        rec = out["fixtures"][0]
        self.assertEqual(rec["record"]["path"], "agreement")
        self.assertEqual(rec["presentation"]["chosen"], "goat")
        self.assertIn("Both engines agree", rec["presentation"]["one_line"])
        self.assertEqual(rec["final_pick"]["source"], "arbiter_final")
        self.assertEqual(rec["final_pick"]["market"], "Over/Under")
        self.assertIn("verified", rec["final_pick"]["tags"])
        self.assertTrue(any(s["legs"] for s in out["slips"]))
        self.assertEqual(out["booking"]["status"], "shadow_refused")
        self.assertEqual(out["booking"]["codes"], [])
        self.assertEqual(
            out["booking"]["manifest"]["manifest_hash_kind"],
            "sha256_fingerprint_not_signature")
        self.assertTrue(all(not p["booked"] for p in out["engine_picks"]))
        self.assertIsNone(out["scored_rows"][0]["arbiter"]["result"])

    def test_missing_core_evidence_fails_closed_named(self):
        p = packet()
        goat = card(p, "goat")
        goat["core"] = {"engine_version": "shadow-1"}
        out = shadow.run_shadow(bundle(p, goat=goat))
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
        out = shadow.run_shadow(bundle(p, oracle=oracle))
        self.assertNotIn("must-not-travel", str(out))
        self.assertNotIn("extra", str(out["fixtures"][0]["oracle_card"]))

    def test_hash_mismatch_and_missing_card_not_arbitrated(self):
        p = packet()
        bad = copy.deepcopy(bundle(p))
        bad["packet"]["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.9
        with self.assertRaises(ac.CardError):
            shadow.run_shadow(bad)
        missing = bundle(p)
        missing["oracle_cards"] = []
        with self.assertRaisesRegex(ValueError, "oracle card missing"):
            shadow.run_shadow(missing)

    def test_no_bet_split_without_checker_rejects_both(self):
        p = packet()
        oracle = card(p, "oracle", decision="no_bet", leg=None,
                      odds=None, probability=None, no_bet_reason="thin_data")
        out = shadow.run_shadow(bundle(p, oracle=oracle))
        rec = out["fixtures"][0]
        self.assertIsNone(rec["record"]["chosen"])
        self.assertEqual(rec["record"]["taxonomy"], "no_bet_vs_pick")
        self.assertEqual(rec["presentation"]["chosen"], "none")
        self.assertEqual(out["summary"]["reject_both"], 1)
        self.assertEqual(out["codes_minted"], 0)

    def test_stage_chain_and_ledger_classify_shadow_modules(self):
        for name in ("arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
                     "arbiter_booking.py", "karpathy_audit.py",
                     "arbiter_shadow.py", "arbiter_config.json"):
            self.assertIn(name, stage_run_chain.STAGE_FILES)
        for name in ("arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
                     "arbiter_booking.py", "karpathy_audit.py",
                     "arbiter_shadow.py"):
            self.assertIn(name, ledger.DISPLAY_FILES)
        self.assertEqual(ledger.unexplained(ledger.build_ledger()), [])


if __name__ == "__main__":
    unittest.main()
