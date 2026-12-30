"""P0 slice 6: H2 classification, H6 ledger, R25 claims, R12 bars.

Run: python3 -m unittest tests.test_p0_h2_h6_claims_bars (from files/)
"""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import checklist_classification as cc
import claims_policy as cp
import daily_bundle_ledger as ledger
import promotion_bars as pb


class TestH2(unittest.TestCase):
    def test_classification_in_sync_with_template(self):
        self.assertEqual(cc.check_sync(), [])

    def test_counts(self):
        items = cc.load()["items"]
        # 22 HARD: postbook-quality joined on 23 Dec 2026 as the
        # approved hard gate on the booked board before delivery.
        self.assertEqual(sum(i["class"] == "HARD" for i in items), 23)
        by_id = {i["id"]: i for i in items}
        self.assertEqual(by_id["postbook-quality"]["class"], "HARD")
        self.assertTrue(by_id["postbook-quality"]["blocking"])
        # 14 SOFT: +paired-feed-recorded (14 Dec harm-feed wiring,
        # non-blocking WARN) +slip-funnel-census (24 Dec 2026,
        # print-only funnel alarm, non-blocking WARN)
        # +bundle-publish (30 Dec 2026 lane D, disclosed ungated
        # FAIL, non-blocking)
        self.assertEqual(sum(i["class"] == "SOFT" for i in items), 14)

    def test_silent_reclassification_detected(self):
        reg = copy.deepcopy(cc.load())
        reg["items"][0]["class"] = "SOFT"  # weaken a HARD gate on paper
        self.assertTrue(cc.check_sync(reg))

    def test_current_fails_owned_and_dated(self):
        for fail in cc.load()["current_fails_2026_12_14"]:
            self.assertEqual(fail["class"], "SOFT")
            self.assertTrue(fail["owner"] and fail["fix_by"] and fail["fix"])


class TestH6(unittest.TestCase):
    def bundle(self, date="2026-12-15"):
        return {"date": date, "picks": [{"id": "sr:match:1", "market": "1X2"}]}

    def test_commit_reveal_and_tamper(self):
        entry = ledger.commit(self.bundle(), committed_at="2026-12-15T06:00+01:00")
        self.assertTrue(ledger.reveal(entry, self.bundle()))
        tampered = self.bundle()
        tampered["picks"][0]["market"] = "BTTS"
        self.assertFalse(ledger.reveal(entry, tampered))
        self.assertEqual(entry["algorithm"], "none")  # unsigned says so

    def test_chain_verifies_and_breaks_loudly(self):
        e1 = ledger.commit(self.bundle("2026-12-15"))
        e2 = ledger.commit(self.bundle("2026-12-16"), prev_hash=e1["entry_hash"])
        self.assertEqual(ledger.verify_chain([e1, e2]), [])
        bad = dict(e2, bundle_hash="f" * 64)
        self.assertTrue(ledger.verify_chain([e1, bad]))
        self.assertTrue(ledger.verify_chain([e2, e1]))  # order matters

    def test_signer_hook(self):
        entry = ledger.commit(self.bundle(), signer=lambda d: "sig:" + d.hex()[:8])
        self.assertEqual(entry["algorithm"], "Ed25519")
        self.assertTrue(entry["signature"].startswith("sig:"))
        self.assertEqual(ledger.verify_chain([entry]), [])

    def test_flag_off_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ledger.jsonl")
            entry = ledger.commit(self.bundle())
            self.assertFalse(ledger.append_entry(path, entry, env={}))
            self.assertFalse(os.path.exists(path))
            self.assertTrue(ledger.append_entry(
                path, entry, env={"GOAT_BUNDLE_LEDGER": "shadow"}))
            self.assertTrue(os.path.exists(path))


class TestClaims(unittest.TestCase):
    def test_hit_rate_bar(self):
        # docs/claims-policy.md bar is 30 days, not 7 (17 Dec 2026 audit)
        ok = {"kind": "hit_rate", "text": "65% hit rate", "n_per_bin": 300,
              "days": 30, "ci": [0.60, 0.70]}
        self.assertEqual(cp.check_claim(ok), [])
        for patch in ({"n_per_bin": 299}, {"days": 7}, {"days": 29},
                      {"ci": None}):
            self.assertTrue(cp.check_claim({**ok, **patch}), patch)

    def test_clv_soft_and_coverage(self):
        ok = {"kind": "clv", "text": "CLV +1.2% (soft)", "coverage": 0.80,
              "labelled_soft": True}
        self.assertEqual(cp.check_claim(ok), [])
        self.assertTrue(cp.check_claim({**ok, "coverage": 0.79}))
        self.assertTrue(cp.check_claim({**ok, "labelled_soft": False}))

    def test_roi_ci_only_never_gate(self):
        self.assertEqual(cp.check_claim(
            {"kind": "roi", "text": "ROI -2%", "ci": [-0.06, 0.02]}), [])
        self.assertTrue(cp.check_claim({"kind": "roi", "text": "ROI -2%"}))
        self.assertTrue(cp.check_claim(
            {"kind": "roi", "text": "ROI", "ci": [0, 1], "used_as_gate": True}))

    def test_profit_never_and_edge_needs_test(self):
        self.assertTrue(cp.check_claim(
            {"kind": "roi", "text": "profitable ROI", "ci": [0, 1]}))
        self.assertTrue(cp.check_claim(
            {"kind": "forecasting_edge", "text": "proven edge"}))
        # Item 10 (16 Dec 2026): the passed flag alone no longer
        # licenses an edge claim; the claim carries its bars.
        self.assertTrue(cp.check_claim(
            {"kind": "forecasting_edge", "text": "edge in obscure leagues",
             "information_test_passed": True}))
        self.assertEqual(cp.check_claim(
            {"kind": "forecasting_edge", "text": "edge in obscure leagues",
             "information_test_passed": True, "days": 7,
             "tier": "obscure",
             "paired_picks": 3000, "paired_ci_upper": -0.001,
             "clv_coverage": 0.80}), [])


class TestBars(unittest.TestCase):
    def test_registry_hashed_dated_and_complete(self):
        reg = pb.load()
        self.assertEqual(pb.check_registry(reg), [])
        ids = {b["id"] for b in reg["bars"]}
        self.assertTrue({"p0-no-under", "p0-global-argmax", "p0-devig",
                         "p0-goals-rich", "h6-bundle-ledger", "r25-claims"} <= ids)

    def test_moving_a_bar_breaks_hash(self):
        reg = copy.deepcopy(pb.load())
        reg["bars"][3]["min_paired_picks"] = 100  # quietly lower the bar
        self.assertTrue(pb.check_registry(reg))

    def test_evaluate_doctrine_bar(self):
        bar = next(b for b in pb.load()["bars"] if b["id"] == "p0-no-under")
        good = {"days": 7, "paired_picks": 3000, "paired_ci_upper": -0.001,
                "family_share": 0.30, "clv_coverage": 0.85,
                "owner_approved": True}
        self.assertEqual(pb.evaluate(bar, good), (True, []))
        for patch in ({"days": 6}, {"paired_picks": 2999},
                      {"paired_ci_upper": 0.0}, {"family_share": 0.36},
                      {"clv_coverage": 0.79}, {"owner_approved": False}):
            ok, reasons = pb.evaluate(bar, {**good, **patch})
            self.assertFalse(ok, patch)
            self.assertTrue(reasons)


if __name__ == "__main__":
    unittest.main()
