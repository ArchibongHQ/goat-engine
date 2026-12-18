#!/usr/bin/env python3
"""B55/Q09: claims ledger check bound to exact copy, record and feed.

The B48 artifact gate decides publishable. This ledger is the check a
human publish step records against the exact copy: every number in the
copy must trace to the public record artifact or the website feed,
banned words and untraceable numbers refuse, and recording a check
never publishes anything.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import calibration_website_feed as feed_mod
import claims_ledger as ledger
import public_record_artifact as pra
from test_public_record_artifact import _day


def _full_record(root):
    for day in range(1, 31):
        _day(root, "2026-11-%02d" % day, 6, 4, 1.0, clv_n=9)
    return pra.build(root), feed_mod.build(root)


class TestClaimsLedger(unittest.TestCase):
    def test_exact_record_copy_allowed_and_bound(self):
        with tempfile.TemporaryDirectory() as d:
            art, feed = _full_record(d)
            self.assertTrue(art["publishable"], art["gate"]["reasons"])
            copy = pra.render_markdown(art)
            verdict = ledger.check_copy(copy, art, feed)
            self.assertTrue(verdict["allowed"], verdict["reasons"])
            self.assertFalse(verdict["published"])
            self.assertEqual(verdict["artifact_fingerprint"],
                             art["fingerprint"])
            path = os.path.join(d, "claims-ledger.jsonl")
            entry = ledger.record_check(copy, art, feed, path,
                                        surface="record")
            self.assertTrue(entry["allowed"])
            self.assertFalse(entry["published"])
            self.assertTrue(ledger.verify_ledger(path)["ok"])
            self.assertTrue(ledger.binding_ok(entry, copy, art, feed)["ok"])
            edited = copy.replace("Hit rate", "Hit rate, updated")
            self.assertFalse(ledger.binding_ok(entry, edited, art, feed)["ok"])

    def test_banned_words_and_untraceable_numbers_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            art, feed = _full_record(d)
            for copy in (
                    "Guaranteed profit for every subscriber.",
                    "Join 10000 users today.",
                    "Hit rate 99.9 percent over 300 decisive picks, "
                    "interval 55.4 to 64.4, as of 2026-11-30.",
                    "Ninety percent hit rate, sample 300, interval "
                    "55.4 to 64.4, as of 2026-11-30."):
                verdict = ledger.check_copy(copy, art, feed)
                self.assertFalse(verdict["allowed"], copy)
            reasons = " ".join(ledger.check_copy(
                "Guaranteed profit, 10000 users.", art, feed)["reasons"])
            self.assertIn("banned word", reasons)
            self.assertIn("untraceable number", reasons)

    def test_thin_record_and_feed_mismatch_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, "2026-12-16", 2, 1, 0.5, clv_n=1)
            art, feed = pra.build(d), feed_mod.build(d)
            verdict = ledger.check_copy(pra.render_markdown(art), art, feed)
            self.assertFalse(verdict["allowed"])
            self.assertIn("not publishable", " ".join(verdict["reasons"]))
        with tempfile.TemporaryDirectory() as d:
            art, feed = _full_record(d)
            feed = dict(feed, hit_rate_pct=61.0)
            verdict = ledger.check_copy(pra.render_markdown(art), art, feed)
            self.assertFalse(verdict["allowed"])
            self.assertIn("feed disagrees", " ".join(verdict["reasons"]))

    def test_cherry_picked_number_without_context_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            art, feed = _full_record(d)
            verdict = ledger.check_copy("Hit rate 60.0 percent.", art, feed)
            self.assertFalse(verdict["allowed"])
            self.assertIn("without", " ".join(verdict["reasons"]))

    def test_ledger_chain_tamper_and_publish_surface_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            art, feed = _full_record(d)
            copy = pra.render_markdown(art)
            path = os.path.join(d, "claims-ledger.jsonl")
            ledger.record_check("Guaranteed profit.", art, feed, path)
            ledger.record_check(copy, art, feed, path)
            rows = [json.loads(line) for line in open(path)]
            self.assertEqual([r["seq"] for r in rows], [1, 2])
            self.assertEqual(rows[1]["prev_hash"], rows[0]["hash"])
            rows[0]["allowed"] = True
            with open(path, "w") as fh:
                for row in rows:
                    fh.write(json.dumps(row) + "\n")
            self.assertFalse(ledger.verify_ledger(path)["ok"])
            with self.assertRaises(ValueError):
                ledger.record_check(copy, art, feed,
                                    os.path.join(d, "app", "web-home",
                                                 "claims-ledger.jsonl"))


if __name__ == "__main__":
    unittest.main()
