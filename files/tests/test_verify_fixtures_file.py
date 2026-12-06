#!/usr/bin/env python3
"""Regression tests for verify_fixtures_file.py check 8 (No booking data).

3 Dec 2026 false positive: the idiom "Libertadores place at stake" in
the Bahia v Atletico-MG verdict rationale (sr:match:66887234) tripped
the old raw-substring "stake" count, failing check 8 on a file with no
booking data (0 of 8 regen codes, 0 "booking journal", 0 "slip code").

The fix (count_stake_leaks): whole-word "stake" only, with the "at
stake" idiom stripped first — word boundaries alone do NOT fix it,
because "stake" in "at stake" IS a whole word.

Run:
    python3 -m unittest discover -s tests -k verify_fixtures -v
    (from the pipeline files dir)
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
sys.path.insert(0, STAGING)
sys.path.insert(0, HERE)

import verify_fixtures_file as vff  # noqa: E402


class TestCountStakeLeaks(unittest.TestCase):
    def test_at_stake_idiom_does_not_trip(self):
        self.assertEqual(vff.count_stake_leaks(
            "Bahia 6th (57pts, Libertadores place at stake) vs Atletico-MG"), 0)
        self.assertEqual(vff.count_stake_leaks(
            "qualification at stake, pride at stake, a place at stake"), 0)
        self.assertEqual(vff.count_stake_leaks("AT STAKE in caps"), 0)
        self.assertEqual(vff.count_stake_leaks("a place at  stake"), 0)

    def test_substring_lookalikes_do_not_trip(self):
        self.assertEqual(vff.count_stake_leaks("a mistake was made"), 0)
        self.assertEqual(vff.count_stake_leaks("stakeholder meeting"), 0)
        self.assertEqual(vff.count_stake_leaks("mistakes and stakeholders"), 0)

    def test_real_stake_leak_does_trip(self):
        self.assertEqual(vff.count_stake_leaks("stake \u20a6 1000 on this slip"), 1)
        self.assertEqual(vff.count_stake_leaks("Stake money now"), 1)
        self.assertEqual(vff.count_stake_leaks("place your stake here"), 1)
        # A genuine leak alongside the idiom still trips exactly once.
        self.assertEqual(vff.count_stake_leaks(
            "the stake is high, and a place at stake too"), 1)

    def test_empty(self):
        self.assertEqual(vff.count_stake_leaks(""), 0)


def _minimal_run_dir(tmp, html_snippet, codes):
    """Build a minimal run dir + HTML that reaches check 8.

    Other checks may fail on the synthetic data; only the CHECK 8 line
    is asserted. codes: dict for codes.json, e.g. {"100 odds": "JKJEBR"}.
    """
    eid = "sr:match:66887234"
    for name, data in {
        "fixtures.json": [{"eventId": eid, "ko": "2026-12-03T20:00:00Z"}],
        "events.json": [{"eventId": eid, "home": "Bahia", "away": "Atletico-MG",
                         "odds": {"markets": [{"outcomes": [{"name": "Home", "odds": 2.0}]}]}}],
        "enrichment_v2.json": {},
        "verdicts.json": {},
        "msport_comparison.json": {},
        "football_data.json": {},
        "codes.json": {"codes": codes},
    }.items():
        with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
            json.dump(data, f)
    html = (
        "<html><body>"
        "<section class='card' id='%s'>" % eid
        + html_snippet +
        "</section></body></html>"
    )
    html_path = os.path.join(tmp, "all_fixtures.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return html_path


def _check8_line(html_path, run_dir):
    proc = subprocess.run(
        [sys.executable,
         os.path.join(STAGING, "verify_fixtures_file.py"),
         "--run-dir", run_dir, "--html", html_path],
        capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.startswith("CHECK 8 "):
            return line
    self_fail = "CHECK 8 line missing from verifier output:\n" + proc.stdout
    raise AssertionError(self_fail)


class TestCheck8EndToEnd(unittest.TestCase):
    """Drive the real verifier CLI on synthetic run dirs; assert the
    CHECK 8 verdict line (other checks are out of scope here)."""

    def test_at_stake_idiom_passes_check8(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _minimal_run_dir(
                tmp, "Libertadores place at stake",
                {"100 odds": "JKJEBR"})
            self.assertIn("PASS", _check8_line(html, tmp))

    def test_mistake_passes_check8(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _minimal_run_dir(tmp, "a mistake in the preview",
                                    {"100 odds": "JKJEBR"})
            self.assertIn("PASS", _check8_line(html, tmp))

    def test_real_booking_code_fails_check8(self):
        # JKJEBR is a real code from the 3 Dec 2026 regen codes.json.
        with tempfile.TemporaryDirectory() as tmp:
            html = _minimal_run_dir(tmp, "slip code JKJEBR booked",
                                    {"100 odds": "JKJEBR"})
            self.assertIn("FAIL", _check8_line(html, tmp))

    def test_stake_money_leak_fails_check8(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _minimal_run_dir(tmp, "stake \u20a6 1000 on this one",
                                    {"100 odds": "JKJEBR"})
            self.assertIn("FAIL", _check8_line(html, tmp))


if __name__ == "__main__":
    unittest.main()
