#!/usr/bin/env python3
"""Ratification tests for holistic item A3 (acceptance.py follow-ups).

Tests the STAGED patched copy (acceptance.py, same directory) —
not the live file. The coordinator applies the staged patches to the live
file; these tests prove the patches work before that happens.

Covers:
  A3-1  suite timeout 300s -> 900s (measured suite runtime ~563s, 513 tests)
  A3-2  evidence-anchor check in the register parser
  A3-3  mutant-red v2: R11 duplicate-eventId + R21 uncoded-no-bet operators
  A3-4  temp-space pre-flight check
  A3-5  checklist step runs in a date-named temp dir (manifest gets written)
  A3-6  suite result-line parsing incl. "OK (skipped=2)"

The mutant/checklist tests use COPIES of the frozen 1 Dec corrected board
files (verdicts_v6_corrected.json / slips_v6_corrected.json / events.json)
in a scratch dir on the large filesystem — never the live run folder, and
never /tmp (a 512 MB tmpfs: the suite needs >=500 MB free and the mutant
step copies ~170 MB of events.json). If the 1 Dec run folder or the gate
scripts are absent, the tests that need them skip instead of failing.

Run from this staging dir:
    TMPDIR=$PWD/tmp python3 -m unittest discover -s tests -v
    (or plain: python3 -m unittest test_a3_ratification -v — the module
    points tempfile at ./tmp itself when TMPDIR is unset)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)  # acceptance.py lives here
sys.path.insert(0, STAGING)
sys.path.insert(0, HERE)

import acceptance  # noqa: E402
from ci_skip import copy_json_fixture, has_path, materialize_json_file  # noqa: E402

# Never let tempfile land on the 512 MB /tmp tmpfs: point it at ./tmp
# (large filesystem) unless the caller already set TMPDIR.
SCRATCH = os.path.join(HERE, "tmp")
os.makedirs(SCRATCH, exist_ok=True)
if not os.environ.get("TMPDIR"):
    os.environ["TMPDIR"] = SCRATCH
    tempfile.tempdir = SCRATCH

RUN_DIR = os.path.expanduser("~/workspace/daily-runs/2026-12-01")
# Repo validator/checklist/register, not the live tree (see
# test_item3_acceptance: live sync shifted the baseline).
GATE_DIR = STAGING
VERDICTS = os.path.join(RUN_DIR, "verdicts_v6_corrected.json")
SLIPS = os.path.join(RUN_DIR, "slips_v6_corrected.json")
EVENTS = os.path.join(RUN_DIR, "events.json")
VALIDATOR = os.path.join(GATE_DIR, "validate_board.py")
CHECKLIST = os.path.join(GATE_DIR, "run_checklist.py")
REGISTER = os.path.join(GATE_DIR, "findings_register.md")

# F-robustness (3c): finding ids intentionally never assigned. The count
# check below derives the expected heading count from the ids themselves
# instead of hardcoding it, so the next filed finding cannot stale it.
# NOTE (register reconcile, 11 Dec 2026): this file reads the LIVE
# register (GATE_DIR). Live and repo registers are reconciled to the
# same 307 entries (F-001–F-316), so this set matches
# test_item3_acceptance.py: the original F-081–F-084 gap plus
# F-305–F-309, claimed in flight by the empty-slip-categories branch.
KNOWN_UNASSIGNED_IDS = {
    "F-081", "F-082", "F-083", "F-084",
    # F-305..F-309 assigned 11 Dec 2026 (empty-slips/methodology fix).
}


def run_validator(verdicts, slips=None, events=None):
    return acceptance.run_validator(VALIDATOR, verdicts, slips, events)


def write_register(text):
    fd, path = tempfile.mkstemp(prefix="a3reg_", suffix=".md", dir=SCRATCH)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


ENTRY = ("### F-999 — Test finding\n\n"
         "- Date: 2026-12-01\n- Severity: LOW\n- Source: test\n"
         "- Claim: something is wrong.\n- Evidence: {ev}\n- Status: open\n"
         "- Fix: fix it.\n- Verifier: nobody yet.\n")


class TimeoutTest(unittest.TestCase):
    """A3-1: the suite step must not time out on the grown suite."""

    def test_suite_timeout_covers_measured_suite(self):
        # Measured 23 Dec 2026: 7806 tests took 694s to 1017s; the
        # old 900s timeout killed live acceptance (exit 124).
        self.assertEqual(acceptance.SUITE_TIMEOUT_S, 1500)


class SuiteResultParseTest(unittest.TestCase):
    """A3-6: the suite step's result line must show on a passing run
    with skips (unittest prints "OK (skipped=2)", not bare "OK")."""

    def test_ok_with_skips_is_found(self):
        combined = "Ran 517 tests in 214.296s\nOK (skipped=2)\n"
        ran, res = acceptance.parse_suite_result(combined)
        self.assertEqual(ran, "Ran 517 tests in 214.296s")
        self.assertEqual(res, "OK (skipped=2)")

    def test_bare_ok_is_found(self):
        _, res = acceptance.parse_suite_result("Ran 152 tests in 10s\nOK\n")
        self.assertEqual(res, "OK")

    def test_failed_is_found(self):
        _, res = acceptance.parse_suite_result(
            "Ran 513 tests in 109s\nFAILED (failures=1, errors=199)\n")
        self.assertTrue(res.startswith("FAILED"))

    def test_no_result_line_is_none(self):
        ran, res = acceptance.parse_suite_result("Ran 517 tests in 214s\n")
        self.assertEqual(ran, "Ran 517 tests in 214s")
        self.assertIsNone(res)


class AnchorTest(unittest.TestCase):
    """A3-2: Evidence must carry a re-runnable anchor, not bare prose."""

    def test_live_register_still_parses_clean(self):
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

    def test_colon_heading_parses_and_bad_heading_fails_closed(self):
        # F-371: colon headings were swallowed into the previous
        # entry and overwrote its evidence. They parse as entries
        # now, and an unrecognised F- heading is an error.
        text = ENTRY.format(ev="validate_board.py:1.").replace(
            "### F-999 \u2014", "### F-999:")
        p = write_register(text)
        try:
            entries, errors = acceptance.parse_register(p)
            self.assertEqual(errors, [])
            self.assertEqual([e["id"] for e in entries], ["F-999"])
        finally:
            os.unlink(p)
        p = write_register("### F-999 Test finding\n\n"
                           "- Date: 2026-12-01\n")
        try:
            _, errors = acceptance.parse_register(p)
            self.assertTrue(any("unparsed" in e for e in errors), errors)
        finally:
            os.unlink(p)

    def test_accepts_file_line_anchor(self):
        p = write_register(ENTRY.format(ev="validate_board.py:87,145."))
        try:
            _, errors = acceptance.parse_register(p)
            self.assertEqual(errors, [])
        finally:
            os.unlink(p)

    def test_accepts_file_only_anchor(self):
        # 29 live entries carry a file reference without :line (e.g.
        # F-057); the rule accepts them — tightening to file:line is
        # follow-up work (F-079), not imposed here.
        p = write_register(ENTRY.format(
            ev="oracle_import_proposal_review_2026-12-01.md §H1."))
        try:
            _, errors = acceptance.parse_register(p)
            self.assertEqual(errors, [])
        finally:
            os.unlink(p)

    def test_accepts_probe_and_evidence_doc_anchors(self):
        for ev in ("probe output: 2 FAIL / 24 WARN.",
                   "evidence_item3.md §3, raw output pasted.",
                   "command: python3 tests/run_tests.py"):
            p = write_register(ENTRY.format(ev=ev))
            try:
                _, errors = acceptance.parse_register(p)
                self.assertEqual(errors, [], ev)
            finally:
                os.unlink(p)

    def test_rejects_bare_prose_evidence(self):
        for ev in ("confirmed during review.",
                   "seen in testing.",
                   "the team agrees this happened."):
            p = write_register(ENTRY.format(ev=ev))
            try:
                _, errors = acceptance.parse_register(p)
                self.assertTrue(
                    any("F-999" in e and "anchor" in e for e in errors),
                    (ev, errors))
            finally:
                os.unlink(p)


class TempSpaceTest(unittest.TestCase):
    """A3-4: the pre-flight check reports short temp space, with remedy."""

    def test_reports_free_space_and_threshold(self):
        ok, free_mb, tmpdir = acceptance.check_temp_space()
        self.assertIsInstance(ok, bool)
        self.assertIsInstance(free_mb, int)
        self.assertTrue(tmpdir)

    def test_low_space_is_not_ok(self):
        real = shutil.disk_usage

        class Fake:
            total = 10 ** 9
            used = 10 ** 9 - 100 * 1024 * 1024
            free = 100 * 1024 * 1024

        shutil.disk_usage = lambda _p: Fake()  # noqa: E731
        try:
            ok, free_mb, _ = acceptance.check_temp_space()
        finally:
            shutil.disk_usage = real
        self.assertFalse(ok)
        self.assertEqual(free_mb, 100)


class MutantV2Test(unittest.TestCase):
    """A3-3: the two restriction mutants must be killed by the validator."""

    def setUp(self):
        for p in (VERDICTS, SLIPS, EVENTS, VALIDATOR):
            if not has_path(p):  # archived .json.gz counts present
                self.skipTest(f"missing fixture: {p}")
        self.td = tempfile.mkdtemp(prefix="a3rat_", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        # Validator subprocess needs a plain events path; materialise
        # the archived sibling into the temp dir, never the run folder.
        self.events_plain = materialize_json_file(EVENTS, self.td)

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_r11_duplicate_eventid_is_killed(self):
        """122 FAIL -> 246 FAIL (F-331 R29: 124 selections incl. duplicate, no story_pick; coherence was 119 -> 122, 11 Dec 2026; Batch A was 103 -> 106:
        frozen board baseline 5 -> 103 FAIL, 98 R27 gate findings); the new FAILs are R11 on the duplicated id
        (x1) plus the duplicated id's own phantom R11 (x2 — the duplicated
        verdict is itself a phantom 11111111 fixture). Baseline is 5 FAIL
        since the NE6 fix-8 backstop (3 phantom R11s + FCSB R25 + Morocco
        R21); it was 2 FAIL before the backstop landed 2 Dec 2026."""
        info = acceptance.build_r11_mutant(VERDICTS, self.td)
        self.assertEqual(info["rule"], "R11")
        # F-212 (5 Dec 2026): the frozen board carries old-weight
        # combined_scores; re-baseline the mutant copy to C1 so R22
        # noise does not drown out the R11 signal under test.
        acceptance.rebaseline_c1_weights(
            os.path.join(self.td, "verdicts_mutant_r11.json"))
        rc, out = run_validator(
            os.path.join(self.td, "verdicts_mutant_r11.json"), SLIPS,
            self.events_plain)
        self.assertEqual(rc, 1, out)
        self.assertIn("R11", out)
        self.assertIn(info["eventId"], out)
        # Re-pin 31 Dec 2026: validator rules landed since the
        # 18 Dec pin moved the frozen-board baseline to 507 FAIL,
        # 34 WARN (measured on the clean copy, item3). Mutant
        # delta proof: this mutant measures 513 FAIL, 34 WARN, the
        # same +6 over clean and same WARN count as the 18 Dec
        # pin (548/544 over 542), so the mutant is still killed
        # by the identical margin; only the baseline moved.
        self.assertIn("513 FAIL", out)
        self.assertEqual(
            int(re.search(r"(\d+) FAIL, 34 WARN", out).group(1)) - 507, 6)

    def test_r21_sel_to_nobet_is_killed(self):
        """1 Dec board has no coded NO_BET, so the sel->nobet variant is
        used: 122 FAIL -> 244 FAIL (F-331 R29 on 122 remaining selections) with a new R21 FAIL (plus 2 R26 slip FAILs).
        Baseline is 5 FAIL since the NE6 fix-8 backstop (3 phantom R11s +
        FCSB R25 + Morocco R21); it was 2 FAIL before the backstop landed
        2 Dec 2026."""
        info, mode = acceptance.build_r21_mutant(VERDICTS, SLIPS, self.td)
        self.assertEqual(mode, "sel->nobet")
        self.assertEqual(info["rule"], "R21")
        # F-212 (5 Dec 2026): re-baseline the mutant copy to C1 (see
        # test_r11 above) so R22 noise does not drown out the R21 signal.
        acceptance.rebaseline_c1_weights(
            os.path.join(self.td, "verdicts_mutant_r21.json"))
        rc, out = run_validator(
            os.path.join(self.td, "verdicts_mutant_r21.json"), SLIPS,
            self.events_plain)
        self.assertEqual(rc, 1, out)
        self.assertIn("R21", out)
        self.assertIn(info["eventId"], out)
        # Re-pin 31 Dec 2026: validator rules landed since the
        # 18 Dec pin moved the frozen-board baseline to 507 FAIL,
        # 34 WARN (measured on the clean copy, item3). Mutant
        # delta proof: this mutant measures 509 FAIL, 34 WARN, the
        # same +2 over clean and same WARN count as the 18 Dec
        # pin (548/544 over 542), so the mutant is still killed
        # by the identical margin; only the baseline moved.
        self.assertIn("509 FAIL", out)
        self.assertEqual(
            int(re.search(r"(\d+) FAIL, 34 WARN", out).group(1)) - 507, 2)

    def test_r21_strip_variant_prefers_coded_nobet(self):
        """Unit-level: with a coded NO_BET present, the strip variant is
        chosen and the code is removed (no validator run needed)."""
        vs = json.load(open(VERDICTS, encoding="utf-8"))
        if isinstance(vs, dict):
            vs = vs["verdicts"]
        vs = [dict(v) if isinstance(v, dict) else v for v in vs]
        vs[0]["verdict"] = "NO_BET"
        vs[0]["no_bet_reason_code"] = "kicked_off"
        vp = os.path.join(self.td, "verdicts.json")
        with open(vp, "w", encoding="utf-8") as f:
            json.dump(vs, f)
        info, mode = acceptance.build_r21_mutant(vp, SLIPS, self.td)
        self.assertEqual(mode, "strip")
        self.assertEqual(info["stripped_code"], "kicked_off")
        mutated = json.load(open(
            os.path.join(self.td, "verdicts_mutant_r21.json"),
            encoding="utf-8"))
        self.assertNotIn("no_bet_reason_code", mutated[0])

    def test_r21_returns_none_when_neither_shape_exists(self):
        """A board with no NO_BET and no in-slip SELECTION leaves the
        operator UNCOVERED instead of failing the step."""
        vs = [{"eventId": "sr:match:1", "verdict": "NO_BET",
               "home": "A", "away": "B"}]
        vp = os.path.join(self.td, "verdicts.json")
        sp = os.path.join(self.td, "slips.json")
        with open(vp, "w", encoding="utf-8") as f:
            json.dump(vs, f)
        with open(sp, "w", encoding="utf-8") as f:
            json.dump({"slips": []}, f)
        info, mode = acceptance.build_r21_mutant(vp, sp, self.td)
        self.assertIsNone(info)
        self.assertIsNone(mode)


class ChecklistDateDirTest(unittest.TestCase):
    """A3-5: run_checklist.py writes a manifest only when the run folder
    basename is a date (run_checklist.py:840). Acceptance step 5 must
    therefore run it in a date-named temp dir."""

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="a3rat_chk_", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_manifest_written_in_date_named_dir(self):
        for p in (VERDICTS, SLIPS, EVENTS, CHECKLIST):
            if not has_path(p):  # archived .json.gz counts present
                self.skipTest(f"missing fixture: {p}")
        run = os.path.join(self.td, "2026-12-01")
        os.makedirs(run)
        for name in ("verdicts_v6_corrected.json", "slips_v6_corrected.json",
                     "booking_v6_corrected.json", "codes_v6_corrected.json",
                     "events.json", "fixtures.json", "coverage.json",
                     "report.html"):
            src = os.path.join(RUN_DIR, name)
            if has_path(src):
                # JSON fixtures may survive only archived (.json.gz).
                if name.endswith(".json"):
                    copy_json_fixture(src, os.path.join(run, name))
                else:
                    shutil.copyfile(src, os.path.join(run, name))
        r = subprocess.run(
            [sys.executable, CHECKLIST, run,
             "--verdicts", "verdicts_v6_corrected.json",
             "--slips", "slips_v6_corrected.json", "--final",
             "--booking", "booking_v6_corrected.json",
             "--codes", "codes_v6_corrected.json"],
            capture_output=True, text=True, timeout=300,
            env={**os.environ, "TMPDIR": SCRATCH})
        # The board itself FAILs (2 true positives + rep-build mismatch),
        # but the manifest must still be written and rep-calib must be
        # N/A (day 1: no yesterday results), not WARN.
        self.assertTrue(os.path.exists(os.path.join(run, "manifest.json")),
                        r.stdout + r.stderr)
        cdata = json.load(open(os.path.join(run, "checklist.json"),
                               encoding="utf-8"))
        items = cdata if isinstance(cdata, list) else cdata.get("items", [])
        calib = [i for i in items
                 if (i.get("id") or i.get("name")) == "rep-calib"]
        self.assertEqual(len(calib), 1)
        self.assertEqual(calib[0]["status"], "N/A")
        self.assertIn("no results.json for 2026-11-30",
                      calib[0].get("evidence", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
