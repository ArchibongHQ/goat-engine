#!/usr/bin/env python3
"""Tests for ORACLE import item 3 (acceptance.py mutant logic + register parser).

Run from the item-3 build dir:
    python3 -m unittest discover -s tests -v

The mutant tests use COPIES of the frozen 1 Dec corrected board files
(verdicts_v6_corrected.json / slips_v6_corrected.json / events.json) in a
temp dir — never the live run folder. The mutant boards built here are
synthetic test fixtures, clearly labelled as such, never presented as real
boards. If the 1 Dec run folder or the gate scripts are absent, the tests
that need them skip instead of failing.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ITEM3 = os.path.dirname(HERE)
sys.path.insert(0, ITEM3)

import acceptance  # noqa: E402

RUN_DIR = os.path.expanduser("~/workspace/daily-runs/2026-12-01")
GATE_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")
VERDICTS = os.path.join(RUN_DIR, "verdicts_v6_corrected.json")
SLIPS = os.path.join(RUN_DIR, "slips_v6_corrected.json")
EVENTS = os.path.join(RUN_DIR, "events.json")
VALIDATOR = os.path.join(GATE_DIR, "validate_board.py")
REGISTER = os.path.join(ITEM3, "findings_register.md")

# F-robustness (3c): finding ids intentionally never assigned. The count
# check below derives the expected heading count from the ids themselves
# instead of hardcoding it, so the next filed finding cannot stale it.
KNOWN_UNASSIGNED_IDS = {"F-081", "F-082", "F-083", "F-084"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def run_validator(verdicts, slips=None, events=None):
    cmd = [sys.executable, VALIDATOR, verdicts]
    if slips:
        cmd += ["--slips", slips]
    if events:
        cmd += ["--events", events]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout


class MutantBoardTest(unittest.TestCase):
    """The prove-it-can-go-red step: the validator must FAIL the mutant board."""

    def setUp(self):
        for p in (VERDICTS, SLIPS, EVENTS, VALIDATOR):
            if not os.path.exists(p):
                self.skipTest(f"missing fixture: {p}")
        self.td = tempfile.mkdtemp(prefix="item3_test_")
        self.v = os.path.join(self.td, "verdicts.json")
        self.s = os.path.join(self.td, "slips.json")
        self.e = os.path.join(self.td, "events.json")
        for src, dst in ((VERDICTS, self.v), (SLIPS, self.s),
                         (EVENTS, self.e)):
            shutil.copyfile(src, dst)
        # F-212 (5 Dec 2026): the frozen board carries old-weight
        # combined_scores; re-baseline the test copy to C1 so R22 noise
        # does not drown out the rules these mutants pin (R11, R21,
        # R25). The frozen file itself is never touched.
        acceptance.rebaseline_c1_weights(self.v)
        self.before = {p: sha256(p) for p in (VERDICTS, SLIPS, EVENTS)}

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_clean_copy_baseline_is_5_fail_21_warn(self):
        """Pins the known state of the frozen 1 Dec corrected board: the
        validator FAILs it on 5 true positives (FCSB DC, Morocco R21, and
        the 3 phantom 11111111 fixtures now caught by the NE6 fix-8 R11
        backstop, landed 2 Dec 2026 — they were R25 WARNs before it).
        Was 2 FAIL / 24 WARN before the backstop."""
        rc, out = run_validator(self.v, self.s, self.e)
        self.assertEqual(rc, 1)
        self.assertIn("5 FAIL, 21 WARN", out)
        self.assertIn("RESULT: FAIL", out)

    def test_mutant_dnb_not_lose_edge_fails_validator(self):
        """A DNB verdict re-edged by the banned not-lose method must FAIL
        (R25): the EV edge and the not-lose edge differ by > 1.5 pts."""
        out_dir = os.path.join(self.td, "mutant")
        info = acceptance.build_mutant_board(self.v, self.s, out_dir)
        dnb = info["dnb"]
        # The banned edge really is far from the EV edge (else the test
        # would be vacuous): Concordia v CFR Cluj, p_win 0.48, p_draw 0.27,
        # odds 1.75 -> EV +11.0, not-lose +31.2.
        self.assertGreater(abs(dnb["mutant_raw_edge"] - dnb["ev_edge"]), 5)
        rc, out = run_validator(os.path.join(out_dir, "verdicts_mutant.json"),
                                os.path.join(out_dir, "slips_mutant.json"),
                                self.e)
        self.assertEqual(rc, 1, out)
        self.assertIn("RESULT: FAIL", out)
        self.assertIn("R25", out)
        self.assertIn(dnb["eventId"], out)

    def test_mutant_under_selection_fails_validator(self):
        """An Under-direction selection must FAIL (R17)."""
        out_dir = os.path.join(self.td, "mutant")
        info = acceptance.build_mutant_board(self.v, self.s, out_dir)
        self.assertEqual(info["under"]["mutant_outcome"], "Under 2.5")
        rc, out = run_validator(os.path.join(out_dir, "verdicts_mutant.json"),
                                os.path.join(out_dir, "slips_mutant.json"),
                                self.e)
        self.assertEqual(rc, 1, out)
        self.assertIn("RESULT: FAIL", out)
        self.assertIn("R17", out)

    def test_mutant_boards_are_labelled_synthetic(self):
        out_dir = os.path.join(self.td, "mutant")
        acceptance.build_mutant_board(self.v, self.s, out_dir)
        readme = os.path.join(out_dir, "MUTANT_README.txt")
        self.assertTrue(os.path.exists(readme))
        with open(readme, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("SYNTHETIC TEST FIXTURE", text)
        self.assertIn("NOT A REAL BOARD", text)
        self.assertIn("never be booked", text)

    def test_mutant_build_does_not_touch_source_files(self):
        out_dir = os.path.join(self.td, "mutant")
        acceptance.build_mutant_board(self.v, self.s, out_dir)
        for p in (VERDICTS, SLIPS, EVENTS):
            self.assertEqual(sha256(p), self.before[p])

    def test_mutant_dnb_uncovered_when_board_has_no_in_slip_dnb(self):
        """F-231 mode 2: a board with no in-slip DNB SELECTION reports
        the DNB mutant UNCOVERED instead of raising, still builds the
        Under mutant, and the validator kills the Under-only board (R17)."""
        vs = json.load(open(self.v, encoding="utf-8"))
        verdicts = vs if isinstance(vs, list) else vs["verdicts"]
        for x in verdicts:
            if not isinstance(x, dict):
                continue
            if x.get("market_family") == "draw_no_bet" or \
                    "draw no bet" in (x.get("market") or "").lower():
                x["market"] = "1X2"
                x["market_family"] = "1x2"
                x["outcome"] = "Home"
        with open(self.v, "w", encoding="utf-8") as f:
            json.dump(vs, f, indent=1)
        out_dir = os.path.join(self.td, "mutant")
        info = acceptance.build_mutant_board(self.v, self.s, out_dir)
        self.assertIsNone(info["dnb"])
        self.assertIsNotNone(info["under"])
        self.assertEqual(info["under"]["mutant_outcome"], "Under 2.5")
        with open(os.path.join(out_dir, "MUTANT_README.txt"),
                  encoding="utf-8") as f:
            self.assertIn("DNB mutant: UNCOVERED", f.read())
        rc, out = run_validator(os.path.join(out_dir, "verdicts_mutant.json"),
                                os.path.join(out_dir, "slips_mutant.json"),
                                self.e)
        self.assertEqual(rc, 1, out)
        self.assertIn("RESULT: FAIL", out)
        self.assertIn("R17", out)

    def test_not_lose_edge_arithmetic(self):
        """Unit check on the Concordia numbers, independent of any file."""
        pw, pd, odds = 0.48, 0.27, 1.75
        fair = (1 - pd) / pw
        ev = pw * (odds - fair) * 100
        not_lose = ((pw + pd) * odds - 1) * 100
        self.assertAlmostEqual(ev, 11.0, places=1)
        self.assertAlmostEqual(not_lose, 31.25, places=2)
        self.assertEqual(round(not_lose, 1), 31.2)  # the mutant's recorded value
        self.assertGreater(abs(not_lose - ev), 5)


class SuiteExemptionTest(unittest.TestCase):
    """F-231 mode 1: only the known pre-existing Livescore failure is exempt."""

    KNOWN_ONLY = (
        "Ran 2886 tests in 610.463s\n\nFAILED (failures=1, skipped=4)\n"
        "FAIL: test_morning_empty_shell_future_kickoff_is_not_yet_published "
        "(test_livescore_phaseb.StepTests."
        "test_morning_empty_shell_future_kickoff_is_not_yet_published)\n")

    def test_known_failure_only_is_exempt(self):
        ran, failed = acceptance.parse_suite_failures(self.KNOWN_ONLY)
        self.assertIsNotNone(ran)
        self.assertEqual(
            failed,
            ["test_morning_empty_shell_future_kickoff_is_not_yet_published"])
        ok, note = acceptance.suite_step_ok(1, ran, failed)
        self.assertTrue(ok)
        self.assertIn("F-231", note)

    def test_known_plus_unknown_is_not_exempt(self):
        out = self.KNOWN_ONLY + (
            "FAIL: test_something_else_broke "
            "(tests.test_other.TestOther.test_something_else_broke)\n")
        ran, failed = acceptance.parse_suite_failures(out)
        self.assertEqual(len(failed), 2)
        ok, _note = acceptance.suite_step_ok(1, ran, failed)
        self.assertFalse(ok)

    def test_crash_without_ran_line_is_not_exempt(self):
        out = ("Traceback (most recent call last):\n"
               "  File \"tests/run_tests.py\", line 1, in <module>\n"
               "ImportError: boom\n")
        ran, failed = acceptance.parse_suite_failures(out)
        self.assertIsNone(ran)
        self.assertEqual(failed, [])
        ok, _note = acceptance.suite_step_ok(1, ran, failed)
        self.assertFalse(ok)

    def test_exit_zero_passes(self):
        ok, note = acceptance.suite_step_ok(0, "Ran 10 tests in 1.0s", [])
        self.assertTrue(ok)
        self.assertIsNone(note)


class ChecklistInputsTest(unittest.TestCase):
    """F-231 mode 3: the temp-copy checklist gets the real booking/verifier files."""

    def test_resolves_dated_names_when_defaults_absent(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("booking_2026-12-07.json",
                         "verifier_result_2026-12-07.json"):
                with open(os.path.join(td, name), "w") as f:
                    f.write("{}")
            booking, verifier = acceptance.resolve_checklist_inputs(
                td, "booking.json", None, "2026-12-07")
            self.assertEqual(booking, "booking_2026-12-07.json")
            self.assertEqual(verifier, "verifier_result_2026-12-07.json")

    def test_explicit_names_win_when_present(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("booking.json", "verifier.json",
                         "booking_2026-12-07.json",
                         "verifier_result_2026-12-07.json"):
                with open(os.path.join(td, name), "w") as f:
                    f.write("{}")
            booking, verifier = acceptance.resolve_checklist_inputs(
                td, "booking.json", "verifier.json", "2026-12-07")
            self.assertEqual(booking, "booking.json")
            self.assertEqual(verifier, "verifier.json")

    def test_missing_verifier_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "booking_2026-12-07.json"),
                      "w") as f:
                f.write("{}")
            booking, verifier = acceptance.resolve_checklist_inputs(
                td, "booking.json", None, "2026-12-07")
            self.assertEqual(booking, "booking_2026-12-07.json")
            self.assertIsNone(verifier)


class RegisterParserTest(unittest.TestCase):
    """The register parser accepts well-formed entries and rejects entries
    without evidence (a claim without evidence is not a finding)."""

    def test_real_register_parses_clean(self):
        if not os.path.exists(REGISTER):
            self.skipTest(f"missing register: {REGISTER}")
        entries, errors = acceptance.parse_register(REGISTER)
        self.assertEqual(errors, [])
        # Count is DERIVED, never hardcoded (F-robustness 3c): the register
        # legitimately grows (203 -> 204 when F-208 was filed 5 Dec 2026),
        # so the expected count is computed from the ids themselves:
        # (last - first + 1) minus the intentionally unassigned gap
        # F-081–F-084. A new F-209 files cleanly without touching this
        # test. The parse-clean assertions above (no errors, no
        # duplicates) are the real gate; the count check only guards
        # against a silently dropped or duplicated heading.
        ids = [e["id"] for e in entries]
        nums = sorted(int(i.split("-")[1]) for i in ids)
        expected = (nums[-1] - nums[0] + 1) - len(KNOWN_UNASSIGNED_IDS)
        self.assertEqual(len(entries), expected)
        self.assertEqual(ids[0], "F-001")
        self.assertEqual(ids[-1], "F-%03d" % nums[-1])
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(sorted(ids), ids)  # headings in filing order
        self.assertFalse(set(ids) & KNOWN_UNASSIGNED_IDS)

    def test_accepts_well_formed_entry(self):
        text = ("### F-999 — Test finding\n\n"
                "- Date: 2026-12-01\n- Severity: LOW\n"
                "- Source: test\n- Claim: something is wrong.\n"
                "- Evidence: test file test.py:1.\n- Status: open\n"
                "- Fix: fix it.\n- Verifier: nobody yet.\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md",
                                         delete=False) as f:
            f.write(text)
            path = f.name
        try:
            entries, errors = acceptance.parse_register(path)
            self.assertEqual(errors, [])
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["fields"]["Evidence"],
                             "test file test.py:1.")
        finally:
            os.unlink(path)

    def test_rejects_entry_without_evidence(self):
        text = ("### F-999 — Test finding\n\n"
                "- Date: 2026-12-01\n- Severity: LOW\n"
                "- Source: test\n- Claim: something is wrong.\n"
                "- Evidence: \n- Status: open\n"
                "- Fix: fix it.\n- Verifier: nobody yet.\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md",
                                         delete=False) as f:
            f.write(text)
            path = f.name
        try:
            _, errors = acceptance.parse_register(path)
            self.assertTrue(any("F-999" in e and "Evidence" in e
                                for e in errors), errors)
        finally:
            os.unlink(path)

    def test_rejects_entry_without_claim(self):
        text = ("### F-999 — Test finding\n\n"
                "- Date: 2026-12-01\n- Severity: HIGH\n"
                "- Source: test\n- Evidence: probe output.\n"
                "- Status: open\n- Fix: fix it.\n- Verifier: nobody yet.\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md",
                                         delete=False) as f:
            f.write(text)
            path = f.name
        try:
            _, errors = acceptance.parse_register(path)
            self.assertTrue(any("F-999" in e and "Claim" in e
                                for e in errors), errors)
        finally:
            os.unlink(path)

    def test_rejects_duplicate_ids(self):
        entry = ("### F-999 — Test finding\n\n"
                 "- Date: 2026-12-01\n- Severity: LOW\n"
                 "- Source: test\n- Claim: something is wrong.\n"
                 "- Evidence: probe output.\n- Status: open\n"
                 "- Fix: fix it.\n- Verifier: nobody yet.\n\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md",
                                         delete=False) as f:
            f.write(entry + entry)
            path = f.name
        try:
            _, errors = acceptance.parse_register(path)
            self.assertTrue(any("duplicate" in e for e in errors), errors)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
