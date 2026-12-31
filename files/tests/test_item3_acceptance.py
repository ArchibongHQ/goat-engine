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
sys.path.insert(0, HERE)

from ci_skip import copy_json_fixture, has_path  # noqa: E402

import acceptance  # noqa: E402

RUN_DIR = os.path.expanduser("~/workspace/daily-runs/2026-12-01")
# Repo validator, not the live tree: a live sync mid-suite shifted
# the frozen-board baseline by 50 FAILs (17 Dec 2026).
GATE_DIR = ITEM3
VERDICTS = os.path.join(RUN_DIR, "verdicts_v6_corrected.json")
SLIPS = os.path.join(RUN_DIR, "slips_v6_corrected.json")
EVENTS = os.path.join(RUN_DIR, "events.json")
VALIDATOR = os.path.join(GATE_DIR, "validate_board.py")
REGISTER = os.path.join(ITEM3, "findings_register.md")

# F-robustness (3c): finding ids intentionally never assigned. The count
# check below derives the expected heading count from the ids themselves
# instead of hardcoding it, so the next filed finding cannot stale it.
# Register reconcile (11 Dec 2026): the live-only entries F-291–F-300
# and F-302–F-304 are ported into this repo register, so they drop out
# of this set. The F-290 id collision is resolved as the live register
# had it: F-290 is the nightly-settlement finding and the Phase 5
# verifier entry (filed in the repo as F-290, PR #139) is F-302. What
# remains unassigned is the original F-081–F-084 gap plus F-305–F-309,
# claimed in flight by the empty-slip-categories branch; remove each
# from the set as its entry lands, or the count check fails.
KNOWN_UNASSIGNED_IDS = {
    "F-081", "F-082", "F-083", "F-084",
}
# D-14 (10 Dec 2026): no extension needed — F-271–F-278 were claimed by
# parallel decisions branches at filing time, but all eight merged before
# this branch rebased onto origin/main, so F-279 files contiguously
# after F-278.
# D-66 (10 Dec 2026): F-287 was claimed in flight by PR #125 (Phase 4)
# and PR #123 (OddsPapi counting) when F-288 was filed, so F-288 filed
# with F-287 unassigned for now. PR #123 lands F-287 on main, so this
# PR drops "F-287" from the set (per the D-66 note: the PR landing
# F-287 must drop it when it rebases, or the count check fails the
# other way: 284 headings against an expected 283).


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
            # Archived 1 Dec events.json survives only as .json.gz;
            # has_path counts that sibling present (30 Dec 2026).
            if not has_path(p):
                self.skipTest(f"missing fixture: {p}")
        self.td = tempfile.mkdtemp(prefix="item3_test_")
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        self.v = os.path.join(self.td, "verdicts.json")
        self.s = os.path.join(self.td, "slips.json")
        self.e = os.path.join(self.td, "events.json")
        for src, dst in ((VERDICTS, self.v), (SLIPS, self.s),
                         (EVENTS, self.e)):
            # Decompresses the archived .json.gz sibling into the
            # temp copy; the run folder is never written.
            copy_json_fixture(src, dst)
        # F-212 (5 Dec 2026): the frozen board carries old-weight
        # combined_scores; re-baseline the test copy to C1 so R22 noise
        # does not drown out the rules these mutants pin (R11, R21,
        # R25). The frozen file itself is never touched.
        acceptance.rebaseline_c1_weights(self.v)
        self.before = {p: sha256(p if os.path.exists(p) else p + ".gz")
                       for p in (VERDICTS, SLIPS, EVENTS)}

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_clean_copy_baseline_is_507_fail_34_warn(self):
        """Pins the known state of the frozen 1 Dec corrected board: the
        validator FAILs it on 241 findings (118 pre-R29 plus 123 F-331 R29 no_story_pick findings, one per frozen selection; 5 pre-Batch-A true positives
        plus 98 Batch A R27 gate findings plus 15 F-326 coherence
        raw_edge_nonpositive findings, 11 Dec 2026 re-baseline; the 5 are FCSB DC, Morocco R21, and
        the 3 phantom 11111111 fixtures now caught by the NE6 fix-8 R11
        backstop, landed 2 Dec 2026 — they were R25 WARNs before it).
        Was 2 FAIL / 24 WARN before the backstop."""
        rc, out = run_validator(self.v, self.s, self.e)
        self.assertEqual(rc, 1)
        # Re-pin 31 Dec 2026: validator rules landed since the
        # 18 Dec pin (542/62) moved the frozen-board baseline to
        # 507 FAIL, 34 WARN, measured here on the clean copy.
        # Mutant delta proof in test_a3_ratification: R11 mutant
        # 513 (+6) and R21 mutant 509 (+2), WARN 34 throughout,
        # identical deltas to the 18 Dec pin, so only the
        # baseline moved and no mutant kill weakened.
        self.assertIn("507 FAIL, 34 WARN", out)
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
            self.assertEqual(sha256(p if os.path.exists(p) else p + ".gz"),
                             self.before[p])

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
