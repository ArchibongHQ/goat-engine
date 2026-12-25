#!/usr/bin/env python3
"""Tests for scored_bundle_consumer.py. Synthetic fixture only.

Run: python3 -m unittest app.web-home.test.test_scored_bundle_consumer
or from app/web-home/test: python3 -m unittest test_scored_bundle_consumer
No third party packages. The signing key below is a synthetic test
value, not a secret, and it signs only the synthetic fixture.
"""
import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from scored_bundle_consumer import (Refused, load_bundle, parse_bundle_text,
                                    render_section, sign)

FIXTURE = (Path(__file__).resolve().parent / "fixtures"
           / "scored-bundle-synthetic.json")
KEY = b"synthetic-test-key-not-a-secret"
NOW = datetime(2026, 12, 26, 1, 0, tzinfo=timezone(timedelta(hours=1)))


def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def load(data, **kw):
    kw.setdefault("allow_synthetic", True)
    return load_bundle(data, key=KEY, now=NOW, **kw)


class TestConsumer(unittest.TestCase):
    def test_synthetic_fixture_loads_and_renders_bundle_numbers_only(self):
        bundle = load(fixture())
        html = render_section(bundle)
        self.assertIn("60.0 percent", html)
        self.assertIn("12 won", html)
        self.assertIn("8 lost", html)
        self.assertIn("2026-12-25", html)
        self.assertIn("21 of 30 scored days", html)

    def test_unavailable_is_never_zero(self):
        html = render_section(load(fixture()))
        self.assertIn("Claimed confidence: Not publicly available.", html)
        self.assertIn("Mean closing line value: Not publicly available.",
                      html)
        self.assertNotIn("claimed confidence: 0", html.lower())

    def test_free_trial_and_legal_copy_no_testimonial_no_payment(self):
        html = render_section(load(fixture()))
        self.assertIn("one coded Free Trial opportunity in total", html)
        self.assertIn("18+", html)
        self.assertIn("No pick is a guaranteed win", html)
        self.assertIn('href="terms.html"', html)
        self.assertIn('href="responsible.html"', html)
        low = html.lower()
        for banned in ("testimonial", "pay", "price", "checkout", "refund"):
            self.assertNotIn(banned, low)

    def test_synthetic_refused_by_default(self):
        with self.assertRaises(Refused):
            load_bundle(fixture(), key=KEY, now=NOW)

    def test_unsigned_and_tampered_refused(self):
        data = fixture()
        del data["signature"]
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["wins"] = 13
        with self.assertRaises(Refused):
            load(data)

    def test_hand_entered_extra_value_refused_even_when_signed(self):
        data = fixture()
        data["headline_hit_rate"] = 99.9
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_stale_and_future_refused(self):
        data = fixture()
        data["generated_at"] = "2026-12-20T00:30:00+01:00"
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["generated_at"] = "2026-12-27T00:30:00+01:00"
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_inconsistent_rate_and_unavailable_zero_refused(self):
        data = fixture()
        data["metrics"]["hit_rate_pct"]["value"] = 61.0
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["metrics"]["claimed_confidence_pct"]["value"] = 0
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_wrong_key_refused(self):
        with self.assertRaises(Refused):
            load_bundle(fixture(), key=b"wrong", now=NOW,
                        allow_synthetic=True)

    def test_duplicate_keys_percent_range_and_future_scored_date(self):
        with self.assertRaises(Refused):
            parse_bundle_text('{"wins": 1, "wins": 2}')
        data = fixture()
        data["metrics"]["claimed_confidence_pct"] = {
            "status": "available", "value": 140.0, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["latest_scored_date"] = "2026-12-27"
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_render_escapes_bundle_id(self):
        data = fixture()
        data["bundle_id"] = "<script>alert(1)</script>"
        data["signature"] = sign(data, KEY)
        html = render_section(load(data))
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
