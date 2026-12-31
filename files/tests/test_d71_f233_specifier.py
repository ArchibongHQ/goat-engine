#!/usr/bin/env python3
"""D-71 / F-233 (10 Dec 2026): Handicap 3-way candidates carry their
line as the specifier at construction.

The defect: build_batch5.py built every handicap_3way candidate with
specifier "" (the outcome key "Away (0:1)" and the market desc line
"Handicap 0:1" were both in hand, but neither reached the candidate).
The merge's capture_pick_specifier cannot fix that shape — the
family's best_line is "" too, so there is nothing to copy (10 Dec
recurrence sr:match:77531726, AL Mosul v Ghaz Al-Shamal, Handicap
Away (0:1) on the Lottery slip). An exact bind on
(market + "" + outcome) can never match, so the leg is dropped at
booking as BOOK_AS_NOT_OFFERED.

The fix: derive the specifier at candidate construction from the
already-parsed desc line — f"hcp={hx}:{ax}" (the E2 form, 7 Dec
mapping "Home (3:0)" -> hcp=3:0, verified by live E2 read). Only
build_batch5 builds handicap_3way candidates, so this is the single
fix site. The merge-level gated copy (capture_pick_specifier,
halves/both_halves) is already covered by
TestF233SpecifierCapture in test_ne6_fields_merge.py and is NOT
re-tested here.

The driver cannot be imported (no __main__ guard — importing it
executes the driver), so the candidate test runs it as a subprocess
in a hermetic stub run dir symlinked to the real 10 Dec run folder,
the same pattern test_d27_half_scoped_clean_sheet uses for batch 4.

Run: python3 -m unittest tests.test_d71_f233_specifier (from files/)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from ci_skip import has_path, materialize_archived_run  # noqa: E402
from hard_gate_fixture import write_ready_gate  # noqa: E402
RUN10 = "/home/hatch/workspace/daily-runs/2026-12-10"
STUB_FIXTURE = "sr:match:77531726"  # AL Mosul v Ghaz Al-Shamal, 10 Dec

HCP_RE = re.compile(r"^hcp=\d+:\d+$")
LINE_FREE_MARKETS = ("1X2", "Double Chance", "Draw No Bet", "GG/NG")


def _read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


def _run_batch5_stub():
    """Run the worktree build_batch5.py in a stub dir; return
    (verdicts_by_id, candidates_by_id). Raises SkipTest when the
    10 Dec run folder is absent."""
    if not has_path(os.path.join(RUN10, "events.json")):
        raise unittest.SkipTest("10 Dec run folder absent: %s" % RUN10)
    batch5 = os.path.join(RUN10, "analysis_batches", "batch_5.json")
    if not has_path(batch5):
        raise unittest.SkipTest("10 Dec batch_5.json absent")
    with tempfile.TemporaryDirectory(prefix="d71-batch5-") as stub:
        # Driver opens plain names; archived .json.gz siblings are
        # decompressed into the stub, source untouched.
        materialize_archived_run(
            RUN10, stub,
            names=("events.json", "enrichment_v2.json",
                   "football_data.json", "msport_comparison.json",
                   "coverage.json", "story_verdicts.json"))
        # Batch drivers fail closed without a ready AI Mode
        # enrichment census in the run folder; the stub carries
        # the shared ready fixture for the 10 Dec board, exactly
        # as golden_check stages it. Gate itself unchanged.
        write_ready_gate(stub, board_date="2026-12-10",
                         generation_id="gen1")
        os.makedirs(os.path.join(stub, "analysis_batches"))
        os.symlink(batch5,
                   os.path.join(stub, "analysis_batches", "batch_5.json"))
        env = dict(os.environ, GOAT_RUN_DIR=stub)
        r = subprocess.run(
            [sys.executable, os.path.join(STAGE, "build_batch5.py")],
            cwd=stub, env=env, capture_output=True, text=True,
            timeout=300)
        assert r.returncode == 0, (
            "batch5 driver rc=%s\n%s\n%s"
            % (r.returncode, r.stdout[-2000:], r.stderr[-2000:]))
        out = os.path.join(stub, "analysis_results", "batch_5.json")
        cand = os.path.join(stub, "analysis_results",
                            "batch_5_candidates.json")
        assert os.path.exists(out), "batch_5.json not written"
        assert os.path.exists(cand), "batch_5_candidates.json not written"
        with open(out) as f:
            verdicts = json.load(f)["verdicts"]
        with open(cand) as f:
            cands = json.load(f)
        return ({v["eventId"]: v for v in verdicts}, cands)


class TestD71Handicap3waySpecifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verdicts, cls.cands = _run_batch5_stub()

    def test_every_handicap_3way_candidate_carries_hcp_specifier(self):
        found = []
        for eid, snap in self.cands.items():
            cands = snap.get("cands", snap if isinstance(snap, list) else [])
            if isinstance(cands, dict):
                cands = cands.get("cands", [])
            for cd in cands:
                if isinstance(cd, dict) and cd.get("family") == "handicap_3way":
                    found.append((eid, cd.get("outcome"),
                                  cd.get("specifier")))
        # 10 Dec batch 5: 14 of 15 fixtures offer market 14, several
        # variants each — a silent empty run would pass vacuously.
        self.assertGreaterEqual(
            len(found), 40,
            "expected dozens of handicap_3way candidates, got %d" % len(found))
        for eid, outcome, spec in found:
            self.assertIsNotNone(spec, "%s %s: specifier is None" % (eid, outcome))
            self.assertRegex(
                spec, HCP_RE,
                "%s %s: specifier %r is not hcp=X:Y" % (eid, outcome, spec))
        specs = {s for _, _, s in found}
        self.assertIn("hcp=0:1", specs)
        self.assertIn("hcp=0:2", specs)
        self.assertIn("hcp=1:0", specs)

    def test_recurrence_fixture_verdict_carries_hcp(self):
        # 10 Dec recurrence: AL Mosul v Ghaz Al-Shamal, Handicap
        # Away (0:1) — was "" at top level, bookAs AND best_line.
        # Test-change-reason (31 Dec 2026): D-27 clean-sheet markets
        # are default on since 16 Dec, and on this replay the 2nd
        # Half Away Clean Sheet candidate (combined 65.06) now
        # outscores Handicap Away (0:1) (59.97), so the verdict
        # winner legitimately changed. The D-71 defect proof is
        # specifier propagation, pinned here on the handicap
        # best_line the verdict record carries, not on which
        # family wins the fixture.
        v = self.verdicts[STUB_FIXTURE]
        best = (v.get("evaluated_families") or {}).get(
            "handicap_3way", {}).get("best_line") or {}
        self.assertEqual(best.get("market"), "Handicap")
        self.assertEqual(best.get("specifier"), "hcp=0:1")
        self.assertEqual(best.get("market_id"), "14")
        self.assertEqual(best.get("outcome"), "Away (0:1)")

    def test_line_free_markets_keep_empty_specifier(self):
        # The fix stamps a specifier only where the market HAS a line.
        # 1X2 / Double Chance / Draw No Bet are line-free: "" is
        # correct there and must not be "fixed" into a fake value.
        checked = 0
        for eid, v in self.verdicts.items():
            if v.get("market") in LINE_FREE_MARKETS:
                self.assertEqual(v.get("specifier"), "",
                                 "%s %s: line-free pick gained %r"
                                 % (eid, v.get("market"),
                                    v.get("specifier")))
                checked += 1
        self.assertGreaterEqual(checked, 1,
                                "no line-free pick in the batch to check")

    def test_driver_source_carries_hcp_derivation(self):
        src = _read("build_batch5.py")
        self.assertIn(
            'add(cand("handicap_3way", "Handicap", f"hcp={hx}:{ax}", k, v, pmap[side], i, False,',
            src)
        # No other handicap_3way candidate construction exists.
        self.assertEqual(src.count('cand("handicap_3way"'), 1)


if __name__ == "__main__":
    unittest.main()
