#!/usr/bin/env python3
"""Tests for build_homepage.py. Synthetic bundle only.

Run from app/web-home/test: python3 -m unittest test_build_homepage
The signing key below is a synthetic test value, not a secret.
"""
import json
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

WEB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEB / "tools"))
import build_homepage
from scored_bundle_consumer import Refused

FIXTURE = WEB / "test" / "fixtures" / "scored-bundle-synthetic.json"
KEY = b"synthetic-test-key-not-a-secret"
NOW = datetime(2026, 12, 26, 1, 0, tzinfo=timezone(timedelta(hours=1)))
TEMPLATE = ("<html><body>\n<!-- scored-proof:start -->\n"
            "<p>placeholder</p>\n<!-- scored-proof:end -->\n"
            "</body></html>\n")


def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def build(template=TEMPLATE, data=None, **kw):
    kw.setdefault("allow_synthetic", True)
    return build_homepage.build_homepage(
        template, fixture() if data is None else data,
        key=KEY, now=NOW, **kw)


class TestBuildHomepage(unittest.TestCase):
    def test_load_runs_before_render_and_only_loaded_result_renders(self):
        order = []
        real_load = build_homepage.load_bundle
        real_render = build_homepage.render_section

        def load_spy(data, **kw):
            order.append("load")
            return real_load(data, **kw)

        def render_spy(bundle):
            order.append("render")
            return real_render(bundle)

        with mock.patch.object(build_homepage, "load_bundle", load_spy), \
                mock.patch.object(build_homepage, "render_section",
                                  render_spy):
            html = build()
        self.assertEqual(order, ["load", "render"])
        self.assertIn("60.0 percent", html)
        self.assertNotIn("placeholder", html)

    def test_unsigned_bundle_never_reaches_render(self):
        data = fixture()
        data["signature"] = {"alg": "HMAC-SHA256", "value": "0" * 64}
        with mock.patch.object(build_homepage, "render_section") as render:
            with self.assertRaises(Refused):
                build(data=data)
        render.assert_not_called()

    def test_synthetic_refused_by_default(self):
        with self.assertRaises(Refused):
            build(allow_synthetic=False)

    def test_unavailable_never_zero_and_copy_holds(self):
        html = build()
        self.assertIn("Claimed confidence: Not publicly available.", html)
        # Test-change-reason, position 19 website restack on 28 Dec 2026:
        # the trial simplification (position 5) replaced the old vault gated
        # reveal with Peter four steps; assert the new wording.
        self.assertIn("next day 3 odds code", html)
        self.assertNotIn("one coded Free Trial opportunity", html)
        self.assertIn("Confidence is interim judgement", html)
        self.assertIn("18+", html)
        self.assertIn('href="terms.html"', html)
        self.assertNotIn("testimonial", html.lower())

    def test_missing_or_duplicate_markers_refuse(self):
        with self.assertRaises(Refused):
            build(template="<html></html>")
        with self.assertRaises(Refused):
            build(template=TEMPLATE + TEMPLATE)


class TestHomepageSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")

    def test_scored_markers_present_once(self):
        self.assertEqual(self.html.count("<!-- scored-proof:start -->"), 1)
        self.assertEqual(self.html.count("<!-- scored-proof:end -->"), 1)

    def test_no_prices_or_payment_faq_on_homepage(self):
        self.assertNotIn('id="pricing"', self.html)
        self.assertNotIn('id="planGrid"', self.html)
        self.assertNotIn("How do I pay?", self.html)
        self.assertNotIn("What are the plans, quotas", self.html)
        self.assertNotIn("Can I get a refund?", self.html)
        self.assertIsNone(re.search(r"₦[\d,]", self.html))
        # Challenge reward merch values are prizes, not plan prices.
        self.assertNotIn("Choose your access", self.html)

    def test_legal_and_trial_wording_kept(self):
        self.assertIn("18+", self.html)
        self.assertIn("Bet responsibly", self.html)
        self.assertIn("next day 3 odds code", self.html)
        self.assertNotIn("one coded Free Trial opportunity", self.html)
        self.assertIn("Not publicly available", self.html)


if __name__ == "__main__":
    unittest.main()
