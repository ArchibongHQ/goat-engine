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


def _spotcheck_run_dir(tmp, rendered_rows, verdict_ids):
    """Run dir where the smallest event has no verdict and no section.

    events.json holds three events: an excluded one with 1 market and
    two verdict fixtures with 2 and 3 markets. rendered_rows maps a
    rendered eventId to how many market rows its HTML block carries,
    so a test can render fewer rows than the event really has.
    """
    market_counts = {"sr:match:9001": 1, "sr:match:9002": 2,
                     "sr:match:9003": 3}
    for name, data in {
        "fixtures.json": [
            {"eventId": eid, "ko": "2026-12-20T0%d:00:00Z" % i}
            for i, eid in enumerate(sorted(market_counts), 1)],
        "events.json": [
            {"eventId": eid, "home": "Home " + eid[-1],
             "away": "Away " + eid[-1],
             "odds": {"markets": [
                 {"name": "Market %d" % j,
                  "outcomes": [{"name": "Home", "odds": 2.0}]}
                 for j in range(n)]}}
            for eid, n in sorted(market_counts.items())],
        "enrichment_v2.json": {},
        "verdicts.json": {"verdicts": [
            {"eventId": eid, "verdict": "SELECTION", "market": "1X2"}
            for eid in verdict_ids]},
        "msport_comparison.json": {},
        "football_data.json": {},
        "codes.json": {"codes": {}},
    }.items():
        with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
            json.dump(data, f)
    blocks = []
    for eid in sorted(rendered_rows):
        rows = "".join(
            "<tr><td>Market %d</td>"
            "<td class='num'>Home @ 2.00</td></tr>" % j
            for j in range(rendered_rows[eid]))
        blocks.append(
            "<section class='card' id='%s'>"
            "<span class='badge pick'>Selection</span>"
            "<details><summary>Fixture data</summary>"
            "<details><summary>(a) Enriched stats</summary>"
            "<table><tr><td>Form</td><td>Not publicly available</td>"
            "</tr></table></details>"
            "<details><summary>(b) Odds comparison</summary>"
            "no comparison entry</details>"
            "<details><summary>(c) xG</summary>"
            "Not publicly available</details>"
            "<details><summary>(d) All markets &amp; odds "
            "(%d markets)</summary><table>%s</table></details>"
            "</details></section>"
            % (eid, market_counts[eid], rows))
    html_path = os.path.join(tmp, "all_fixtures.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write("<html><body>" + "".join(blocks) + "</body></html>")
    return html_path


def _run_verifier(html_path, run_dir):
    return subprocess.run(
        [sys.executable,
         os.path.join(STAGING, "verify_fixtures_file.py"),
         "--run-dir", run_dir, "--html", html_path],
        capture_output=True, text=True)


class TestSpotCheckExcludedEvent(unittest.TestCase):
    """20 Dec 2026: the smallest event in events.json was a real
    fixture excluded from the verdicts, so it had no HTML section.
    Spot-check selection read it from all events and crashed with
    KeyError instead of recording a check result."""

    def test_excluded_smallest_event_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _spotcheck_run_dir(
                tmp, {"sr:match:9002": 2, "sr:match:9003": 3},
                ["sr:match:9002", "sr:match:9003"])
            proc = _run_verifier(html, tmp)
            self.assertNotIn("KeyError", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertIn("SUMMARY:", proc.stdout)
            self.assertIn("CHECK 3 [Markets completeness]: PASS",
                          proc.stdout)
            self.assertIn("spot-check smallest: sr:match:9002",
                          proc.stdout)

    def test_rendered_fixture_missing_markets_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _spotcheck_run_dir(
                tmp, {"sr:match:9002": 1, "sr:match:9003": 3},
                ["sr:match:9002", "sr:match:9003"])
            proc = _run_verifier(html, tmp)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertIn("CHECK 3 [Markets completeness]: FAIL",
                          proc.stdout)

    def test_verdict_fixture_without_section_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = _spotcheck_run_dir(
                tmp, {"sr:match:9003": 3},
                ["sr:match:9002", "sr:match:9003"])
            proc = _run_verifier(html, tmp)
            self.assertNotIn("KeyError", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertIn("SUMMARY:", proc.stdout)
            self.assertIn("CHECK 1 [Fixture presence]: FAIL",
                          proc.stdout)


class TestManifestBuilderPath(unittest.TestCase):
    """20 Dec 2026 closeout: the manifest hashes the builder copy in
    the run folder. A rerun from the repo must hash that copy, not
    the newer builder beside the verifier, or check 9 fails on a
    file that was proven at delivery."""

    def test_run_folder_builder_wins_over_verifier_builder(self):
        with tempfile.TemporaryDirectory() as run, \
                tempfile.TemporaryDirectory() as repo:
            for folder in (run, repo):
                with open(os.path.join(folder, "build_fixtures_file.py"),
                          "w", encoding="utf-8") as f:
                    f.write(folder)
            path = vff.manifest_builder_path(
                run, {"builder": "build_fixtures_file.py"},
                verifier_dir=repo)
            self.assertEqual(
                path, os.path.join(run, "build_fixtures_file.py"))

    def test_verifier_builder_is_fallback_without_run_copy(self):
        with tempfile.TemporaryDirectory() as run, \
                tempfile.TemporaryDirectory() as repo:
            with open(os.path.join(repo, "build_fixtures_file.py"),
                      "w", encoding="utf-8") as f:
                f.write("builder")
            path = vff.manifest_builder_path(
                run, {"builder": "build_fixtures_file.py"},
                verifier_dir=repo)
            self.assertEqual(
                path, os.path.join(repo, "build_fixtures_file.py"))

    def test_manifest_builder_name_cannot_escape_run_folder(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "build_fixtures_file.py"),
                      "w", encoding="utf-8") as f:
                f.write("builder")
            path = vff.manifest_builder_path(
                run, {"builder": "../build_fixtures_file.py"},
                verifier_dir=run)
            self.assertEqual(
                path, os.path.join(run, "build_fixtures_file.py"))


if __name__ == "__main__":
    unittest.main()
