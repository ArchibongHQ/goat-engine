"""Slice 10, 18 Dec 2026: refresh transport must be curl, not urllib.

book_slips_api, acquire and sweep all read the book through curl
because urllib truncates/drops on this egress path. The refresh
path was the last urllib reader, and its 1.74MB listing pages
died with IncompleteRead all afternoon while curl paths worked.
Default transport is now curl with --compressed; the urlopen_fn
injection stays for offline tests.
"""
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import refresh_selection_odds as r

LISTING = {"bizCode": 10000, "data": {"totalNum": 1, "tournaments": [
    {"events": [{"eventId": "sr:match:1", "markets": [
        {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
         "outcomes": [{"desc": "Over 2.5", "odds": 1.9}]}]}]}]}}


class FakeRun:
    """subprocess.run stand-in returning queued (rc, body, status)."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, args, capture_output=True, timeout=None):
        self.calls.append(args)
        rc, body, status = self.replies.pop(0)
        stdout = body + ("\n%d" % status).encode()
        return subprocess.CompletedProcess(args, rc, stdout, b"")


class CurlTransportTest(unittest.TestCase):
    def test_default_listing_transport_is_curl_compressed(self):
        fake = FakeRun([(0, json.dumps(LISTING).encode(), 200)])
        by, req = r.fetch_listing_batch(
            ["18"], sleep_fn=lambda s: None, pace=0, run_fn=fake)
        self.assertIn("sr:match:1", by)
        self.assertEqual(req, 1)
        args = fake.calls[0]
        self.assertEqual(args[0], "curl")
        self.assertIn("--compressed", args)
        self.assertIn("-m", args)

    def test_curl_truncation_retries_and_logs_cause(self):
        # curl exit 18: transfer closed with bytes remaining.
        fake = FakeRun([(18, b'{"bizCode":10000,"data":{"tour', 200),
                        (0, json.dumps(LISTING).encode(), 200)])
        logs, sleeps = [], []
        by, req = r.fetch_listing_batch(
            ["18"], sleep_fn=sleeps.append, pace=0, run_fn=fake,
            log_fn=logs.append)
        self.assertIn("sr:match:1", by)
        self.assertEqual(req, 2)
        self.assertTrue(any("curl_rc_18" in line for line in logs), logs)

    def test_curl_http_504_retries(self):
        fake = FakeRun([(0, b"gateway timeout", 504),
                        (0, json.dumps(LISTING).encode(), 200)])
        logs = []
        by, req = r.fetch_listing_batch(
            ["18"], sleep_fn=lambda s: None, pace=0, run_fn=fake,
            log_fn=logs.append)
        self.assertIn("sr:match:1", by)
        self.assertEqual(req, 2)
        self.assertTrue(any("http_504" in line for line in logs), logs)

    def test_event_fetch_default_is_curl_and_429_hard_stops(self):
        fake = FakeRun([(0, b"too many", 429)])
        payload = r._fetch_once("sr:match:42", None, run_fn=fake)
        self.assertEqual(payload.get("http_status"), 429)
        self.assertEqual(fake.calls[0][0], "curl")
        self.assertIn("--compressed", fake.calls[0])


if __name__ == "__main__":
    unittest.main()
