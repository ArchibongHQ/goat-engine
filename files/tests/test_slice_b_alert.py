#!/usr/bin/env python3
"""Slice B item 9 tests: price-collapse alert detector.

Runs against the repo price_collapse_alert.py in files/.
Usage: python3 tests/test_slice_b_alert.py
Exit 0 = all pass.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import price_collapse_alert as alert_mod  # noqa: E402


def pick(odds, **kw):
    base = {"eventId": "sr:match:1", "verdict": "SELECTION",
            "home": "Mansfield Town", "away": "Stockport County FC",
            "league": "League Two", "kickoff_wat": "2026-12-01 20:45:00+01:00",
            "market": "Away Team Total Corners", "market_family": "corners",
            "outcome": "Over 4.5", "odds": odds}
    base.update(kw)
    return base


def close(odds, usable=False):
    return {"odds": odds, "reference": "sportybet_close",
            "source": "sportybet:close",
            "retrieved_at": "2026-12-01T19:42:48Z",
            "usable": usable, "usable_why": "no partner concept"}


class TestDetector(unittest.TestCase):
    def test_mansfield_evidence_fires(self):
        # Review §8(c): Away corners Over 4.5 @1.41 drifted to ~4.19.
        a = alert_mod.collapse_alert(pick(1.41), close(4.19))
        self.assertIsNotNone(a)
        self.assertAlmostEqual(a["move_against_pct"], 197.16, places=1)
        self.assertAlmostEqual(a["clv_log"], -1.09, places=2)
        self.assertEqual(a["alert"], "price_collapse_gt_15pct")
        # The evidence close is unusable-stamped: the alert still fires
        # and says so on the record.
        self.assertFalse(a["closing_usable"])

    def test_notts_county_evidence_fires(self):
        # Review §8(c): Away corners Over 4.5 @2.35 drifted to ~6.3.
        a = alert_mod.collapse_alert(
            pick(2.35, home="Notts County", away="AFC Wimbledon"),
            close(6.3))
        self.assertIsNotNone(a)
        self.assertAlmostEqual(a["move_against_pct"], 168.09, places=1)
        self.assertAlmostEqual(a["clv_log"], -0.99, places=2)

    def test_small_move_does_not_fire(self):
        # +8.3% is inside the threshold.
        self.assertIsNone(alert_mod.collapse_alert(pick(1.20), close(1.30)))

    def test_boundary_exactly_15pct_does_not_fire(self):
        # Strictly greater than 15%: exactly +15% (2.00 -> 2.30) is not
        # a collapse; just above it (2.00 -> 2.31) is.
        self.assertIsNone(alert_mod.collapse_alert(pick(2.00), close(2.30)))
        self.assertIsNotNone(alert_mod.collapse_alert(pick(2.00), close(2.31)))

    def test_shortening_price_never_fires(self):
        # The market moved WITH the pick (1.50 -> 1.30): no alert.
        self.assertIsNone(alert_mod.collapse_alert(pick(1.50), close(1.30)))

    def test_no_close_no_alert(self):
        self.assertIsNone(alert_mod.collapse_alert(pick(1.41), None))
        self.assertIsNone(alert_mod.collapse_alert(pick(1.41), {}))

    def test_no_analysis_odds_no_alert(self):
        self.assertIsNone(alert_mod.collapse_alert(pick(None), close(4.19)))

    def test_usable_flag_carried(self):
        a = alert_mod.collapse_alert(pick(1.41), close(4.19, usable=True))
        self.assertTrue(a["closing_usable"])

    def test_detect_collapses_skips_no_bets(self):
        verdicts = [pick(1.41),
                    dict(pick(2.35), verdict="NO_BET"),
                    # A different event with no recorded close: no alert.
                    dict(pick(4.0), eventId="sr:match:2")]
        cp = {"sr:match:1": [dict(close(4.19), market_id="99",
                                  specifier="", outcome="Over 4.5")]}
        # The simple lookup matches on market_id/spec/outcome: give the
        # verdict the matching market_id so the close is found.
        verdicts[0] = dict(verdicts[0], market_id="99", specifier="")
        verdicts[2] = dict(verdicts[2], market_id="99", specifier="")
        alerts = alert_mod.detect_collapses(verdicts, cp, [])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["analysis_odds"], 1.41)


class TestSendDigest(unittest.TestCase):
    """Decision 3 (6 Dec 2026): the digest goes to BOTH Telegram and
    main chat, digest-only (one message per run), ONLY when there are
    alerts. No per-alert send. Verified with a mock sender -- no real
    Telegram call is ever made by a test."""

    def _digest_file(self, tmp, n_alerts=2):
        path = os.path.join(tmp, "price_collapse_digest_2026-12-05.md")
        alerts = [pick(1.41)] * n_alerts
        alert_mod.write_digest(
            [alert_mod.collapse_alert(p, close(4.19)) for p in alerts],
            path, "2026-12-05")
        return path

    def test_zero_alerts_sends_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._digest_file(tmp, n_alerts=0)
            calls = []
            res = alert_mod.send_digest(
                path, "2026-12-05", 0, sender=calls.append)
            self.assertFalse(res["sent"])
            self.assertEqual(calls, [])  # no Telegram send attempted
            self.assertIn("0 alerts", res["main_chat"]["action"])

    def test_n_alerts_dry_run_would_send_one_document(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._digest_file(tmp, n_alerts=2)
            res = alert_mod.send_digest(path, "2026-12-05", 2,
                                        dry_run=True)
            self.assertTrue(res["sent"])  # would send
            cmd = res["telegram"]["command"]
            # ONE Telegram message, as a document (not send-text --
            # send-text is gated by the picks-text rule C6).
            self.assertIn("send-document", cmd)
            self.assertNotIn("send-text", cmd)
            self.assertIn("send_telegram.py", cmd[1])
            self.assertIn("1115144531", cmd)  # @goat_punter_bot chat
            self.assertIn(path, cmd)
            self.assertIn("2026-12-05", cmd)
            # Digest-specific ledger, never the board's ledger.
            self.assertIn(alert_mod.DIGEST_LEDGER_NAME,
                          " ".join(cmd))
            self.assertTrue(res["telegram"]["dry_run"])
            # Main chat handoff: the digest file for the agent to post.
            self.assertEqual(res["main_chat"]["digest_path"], path)
            self.assertIn("Price-collapse digest",
                          res["main_chat"]["digest_text"])

    def test_n_alerts_mock_sender_called_exactly_once(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._digest_file(tmp, n_alerts=3)
            calls = []
            res = alert_mod.send_digest(path, "2026-12-05", 3,
                                        sender=lambda c: calls.append(c))
            self.assertTrue(res["sent"])
            # Digest-only: exactly ONE send for the whole run, never
            # one per alert (3 alerts -> 1 send).
            self.assertEqual(len(calls), 1)
            self.assertIn("send-document", calls[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
