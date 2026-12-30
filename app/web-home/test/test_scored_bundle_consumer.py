#!/usr/bin/env python3
"""Tests for scored_bundle_consumer.py. Synthetic fixture only.

Run: python3 -m unittest app.web-home.test.test_scored_bundle_consumer
or from app/web-home/test: python3 -m unittest test_scored_bundle_consumer
No third party packages. The signing key below is a synthetic test
value, not a secret, and it signs only the synthetic fixture.
"""
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from scored_bundle_consumer import (Refused, load_bundle, main,
                                    parse_bundle_text, render_section, sign)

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
        self.assertIn("Hit rate: Not publicly available.", html)
        self.assertNotIn("60.0 percent", html)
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
        # Test-change-reason: position 5 trial simplification wording.
        self.assertIn("next day 3 odds code", html)
        self.assertNotIn("one coded Free Trial opportunity", html)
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

    def test_huge_integer_metric_and_wins_refuse_cleanly(self):
        data = fixture()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 10 ** 400, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["wins"] = 10 ** 400
        data["losses"] = 0
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 100.0,
            "denominator": 10 ** 400}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_huge_integer_command_line_exits_two_no_traceback(self):
        data = fixture()
        data["generated_at"] = datetime.now(
            timezone(timedelta(hours=1))).isoformat()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 10 ** 400, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            json.dump(data, handle)
            path = handle.name
        os.environ["SCORED_BUNDLE_TEST_KEY"] = KEY.decode("utf-8")
        out, err = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--bundle", path,
                             "--key-env", "SCORED_BUNDLE_TEST_KEY",
                             "--allow-synthetic"])
        finally:
            os.unlink(path)
            del os.environ["SCORED_BUNDLE_TEST_KEY"]
        self.assertEqual(code, 2)
        self.assertIn("refused:", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
        self.assertEqual(out.getvalue(), "")

    def test_non_finite_constants_refuse_through_library(self):
        for text in ('{"value": NaN}', '{"value": Infinity}',
                     '{"value": -Infinity}'):
            with self.assertRaises(Refused):
                parse_bundle_text(text)
        data = fixture()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": float("nan"),
            "denominator": 20}
        with self.assertRaises(Refused):
            load(data)

    def test_schema_version_boolean_refuses(self):
        data = fixture()
        data["schema_version"] = True
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_denominator_labels_match_each_metric(self):
        data = fixture()
        data.update(scored_days=30, wins=1800, losses=1200, pushes=0)
        data["claims_evidence"] = {
            "per_bin_min_resolved": 300,
            "hit_rate_ci95_pct": [50.0, 70.0],
            "clv_coverage_pct": 90.0,
            "clv_close_source": "SportyBet close"}
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 60.0, "denominator": 3000}
        data["metrics"]["claimed_confidence_pct"] = {
            "status": "available", "value": 55.0, "denominator": 3000}
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 2.5, "denominator": 2700}
        data["signature"] = sign(data, KEY)
        html = render_section(load(data))
        self.assertIn("over 3000 decisive picks.", html)
        self.assertIn(
            "over 3000 decisive picks with a signed claimed confidence.",
            html)
        self.assertIn("over 2700 picks with a closing price.", html)

    def test_absurd_denominator_and_clv_value_refuse(self):
        data = fixture()
        data["metrics"]["claimed_confidence_pct"] = {
            "status": "available", "value": 55.0, "denominator": 999999}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 99999, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 2.5, "denominator": 22}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_render_section_refuses_unvalidated_inconsistent_bundle(self):
        data = fixture()
        data["wins"] = 13
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 60.0, "denominator": 20}
        with self.assertRaises(Refused):
            render_section(data)
        data = fixture()
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 10 ** 400, "denominator": 20}
        with self.assertRaises(Refused):
            render_section(data)

    def test_render_escapes_bundle_id(self):
        data = fixture()
        data["bundle_id"] = "<script>alert(1)</script>"
        data["signature"] = sign(data, KEY)
        html = render_section(load(data))
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)


    def test_available_below_claims_bars_refused(self):
        # Hit rate at 21 scored days, claimed without interval, and
        # CLV at 80 percent coverage each refuse even when signed.
        data = fixture()
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 60.0, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["scored_days"] = 30
        data["claims_evidence"]["per_bin_min_resolved"] = 300
        data["metrics"]["claimed_confidence_pct"] = {
            "status": "available", "value": 55.0, "denominator": 15}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["claims_evidence"].update(
            clv_coverage_pct=80.0, clv_close_source="SportyBet close")
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 2.5, "denominator": 18}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_claims_evidence_must_tie_to_counts(self):
        data = fixture()
        data["scored_days"] = 30
        data["claims_evidence"].update(
            per_bin_min_resolved=300, hit_rate_ci95_pct=[50.0, 70.0])
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 60.0, "denominator": 20}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)
        data = fixture()
        data["claims_evidence"].update(
            clv_coverage_pct=90.0, clv_close_source="SportyBet close")
        data["metrics"]["mean_clv_pct"] = {
            "status": "available", "value": 2.5, "denominator": 18}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_claimed_denominator_below_per_bin_bands_refused(self):
        data = fixture()
        data.update(scored_days=30, wins=1800, losses=1200, pushes=0)
        data["claims_evidence"].update(
            per_bin_min_resolved=300, hit_rate_ci95_pct=[58.0, 62.0])
        data["metrics"]["claimed_confidence_pct"] = {
            "status": "available", "value": 55.0, "denominator": 15}
        data["signature"] = sign(data, KEY)
        with self.assertRaises(Refused):
            load(data)

    def test_available_above_claims_bars_renders(self):
        data = fixture()
        data.update(scored_days=30, wins=1800, losses=1200, pushes=0)
        data["claims_evidence"] = {
            "per_bin_min_resolved": 300,
            "hit_rate_ci95_pct": [58.0, 62.0],
            "clv_coverage_pct": 90.0,
            "clv_close_source": "SportyBet close"}
        data["metrics"]["hit_rate_pct"] = {
            "status": "available", "value": 60.0, "denominator": 3000}
        data["signature"] = sign(data, KEY)
        self.assertIn("60.0 percent", render_section(load(data)))

if __name__ == "__main__":
    unittest.main()
