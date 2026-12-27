#!/usr/bin/env python3
"""ESPN empty body producer: an empty or whitespace body is not a feed.

Recorded failure: ESPN answered HTTP 202 with an empty body. fetch_feed
returned it as success, the caller then reported a generic XML parse
error, and no retry happened. These tests pin the producer contract:
empty body retries inside the existing paced route, then fails named
with its HTTP status. No live fetch runs here.
"""
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import rss_news  # noqa: E402

FEED = {"name": "espn", "url": "https://example.invalid/espn/rss"}
VALID = b"<rss><channel><item><title>Arsenal win</title></item></channel></rss>"


class EmptyBodyFetchTest(unittest.TestCase):
    def run_fetch(self, side_effect):
        with mock.patch.object(rss_news, "_http_get", side_effect=side_effect) as get, \
                mock.patch.object(rss_news.time, "sleep") as sleep:
            result = rss_news.fetch_feed(FEED)
        return result, get, sleep

    def test_202_empty_body_retries_then_fails_named(self):
        (status, body, error), get, _ = self.run_fetch([(202, b"")] * 3)
        self.assertEqual(status, 202)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertIn("202", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_whitespace_body_is_empty(self):
        (status, body, error), get, _ = self.run_fetch([(200, b"  \n\t ")] * 3)
        self.assertEqual(status, 200)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_202_empty_then_valid_recovers(self):
        (status, body, error), get, _ = self.run_fetch(
            [(202, b""), (200, VALID)])
        self.assertEqual(status, 200)
        self.assertEqual(body, VALID)
        self.assertIsNone(error)
        self.assertEqual(get.call_count, 2)

    def test_valid_body_unchanged_single_call(self):
        (status, body, error), get, sleep = self.run_fetch([(200, VALID)])
        self.assertEqual((status, body, error), (200, VALID, None))
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_utf8_bom_only_body_is_empty(self):
        (status, body, error), get, _ = self.run_fetch([(202, b"\xef\xbb\xbf")] * 3)
        self.assertEqual(status, 202)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_bom_plus_whitespace_body_is_empty(self):
        (status, body, error), get, _ = self.run_fetch(
            [(200, b"\xef\xbb\xbf \n\t")] * 3)
        self.assertEqual(status, 200)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_utf16_bom_only_body_is_empty(self):
        for bom in (b"\xff\xfe", b"\xfe\xff"):
            (status, body, error), get, _ = self.run_fetch([(200, bom)] * 3)
            self.assertIsNone(body)
            self.assertIn("empty body", error)
            self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_whitespace_before_bom_body_is_empty(self):
        (status, body, error), get, _ = self.run_fetch(
            [(200, b" \n\t\xef\xbb\xbf")] * 3)
        self.assertEqual(status, 200)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_bom_whitespace_bom_body_is_empty(self):
        (status, body, error), get, _ = self.run_fetch(
            [(200, b"\xef\xbb\xbf \xef\xbb\xbf")] * 3)
        self.assertEqual(status, 200)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_interleaved_marks_and_whitespace_body_is_empty(self):
        body_bytes = b" \xff\xfe\n\xef\xbb\xbf\t\xfe\xff "
        (status, body, error), get, _ = self.run_fetch([(202, body_bytes)] * 3)
        self.assertEqual(status, 202)
        self.assertIsNone(body)
        self.assertIn("empty body", error)
        self.assertEqual(get.call_count, rss_news.RETRIES)

    def test_bom_prefixed_valid_body_unchanged_single_call(self):
        bom_valid = b"\xef\xbb\xbf" + VALID
        (status, body, error), get, sleep = self.run_fetch([(200, bom_valid)])
        self.assertEqual((status, body, error), (200, bom_valid, None))
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_429_still_hard_stop_no_retry(self):
        err = urllib.error.HTTPError(FEED["url"], 429, "Too Many", None, None)
        (status, body, error), get, _ = self.run_fetch(err)
        self.assertEqual(status, 429)
        self.assertIsNone(body)
        self.assertIn("rate limited", error)
        self.assertEqual(get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
