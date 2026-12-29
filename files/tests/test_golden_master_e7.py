#!/usr/bin/env python3
"""Tests for the E7 golden master (behaviour-lock).

Standalone: python3 tests/test_golden_master_e7.py   (from this staging dir)
Live integration: copy this file to the pipeline files tests/ dir and the
corpus + golden_master.py beside it; run_tests.py discovers it.

Stdlib only (unittest + subprocess). The end-to-end tests run the LIVE
gate code (validate_board.py / verify_board.py) as subprocesses against
temp copies of the frozen corpus — nothing is written into the live run
folder or the live files dir. A full run takes ~3 minutes: one
golden_master check re-runs the gate three times over the 176 MB events
packet (~2.5 min); the mutation test re-runs it once more. The fast
tests (manifest, pinned failures, no-Under scan, compare unit, --as-of
patch) take seconds.

What each test proves:
  (a) the corpus is intact (manifest hashes);
  (b) the frozen outputs pin the KNOWN-FAILING corrected board, not a
      clean one and not the buggy v6 board (M3);
  (c) the gate reproduces the frozen outputs byte-for-byte, twice
      (C1 section 12.3 determinism);
  (d) a behaviour change FAILS the master with a named diff (mutation);
  (e) the frozen board contains no Under-direction selection (rule 17);
  (f) the no-removal invariant holds on the frozen board;
  (g) promote refuses without a reviewed reason;
  (h) the staged --as-of patch pins validate_board's wall-clock read,
      staged hermetically (full import closure, clean subprocess
      environment) so shard order and ambient state cannot move it.
"""

import ast
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
# ci_skip lives beside this file. Put HERE on the path first so
# the import works from any runner (module, discover or direct),
# not only when the tests dir is already on sys.path.
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from ci_skip import requires_fixture  # noqa: E402


def _resolve(name, *candidates):
    """Resolve a staged path in either layout: staging (sibling dirs) or
    live (golden_master/ subdir under the pipeline files dir)."""
    env = os.environ.get("GOAT_GOLDEN_" + name.upper())
    if env:
        return env
    for cand in candidates:
        if os.path.exists(cand):
            return cand
    # Neither layout present: name the repo layout (last
    # candidate), so a sparse checkout failure points at
    # files/golden_master, the path actually excluded.
    return candidates[-1]


CORPUS = _resolve("corpus", os.path.join(STAGING, "corpus"),
                  os.path.join(STAGING, "golden_master", "corpus"))
GOLDEN = _resolve("script", os.path.join(STAGING, "golden_master.py"),
                  os.path.join(STAGING, "golden_master", "golden_master.py"))
PATCH = _resolve("patch", os.path.join(STAGING, "patches",
                                       "validate_board_asof.patch"),
                 os.path.join(STAGING, "golden_master", "patches",
                              "validate_board_asof.patch"))
# The two end-to-end tests re-run the gate over the 176 MB events packet
# (~3 min). They run by default; set GOAT_GOLDEN_E2E=0 to skip them (e.g.
# a pre-booking run) — the fast tests still guard the corpus. CI/nightly
# must run with the default (E2E on).
RUN_E2E = os.environ.get("GOAT_GOLDEN_E2E", "1") != "0"
LIVE_FILES = os.environ.get(
    "GOAT_LIVE_FILES",
    "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"

FROZEN_BOARD_HASH = "926401bd815b7a900997cc3815f8464456a4014efd6e87b1796c7cc506a99bb7"
KNOWN_FAILS = [
    "R25 Fotbal Club FCSB v AFK Csikszereda Miercurea Ciuc",
    "R21 Morocco v Venezuela",
    # v3: the NE6 fix-8 R11 phantom backstop (landed 2 Dec 2026) catches
    # the frozen board's 3 phantom 11111111 fixtures as FAILs (they were
    # R25 WARNs under v2).
    "R11 Gomora United v North West University FC",
    "R11 Midlands Wanderers v Lerumo Lions",
    "R11 Orbit College FC v Cape Town City F.C.",
]


def sha256_file(path):
    h = hashlib.sha256()
    if not os.path.isfile(path) and os.path.isfile(path + ".gz"):
        import gzip
        opener = gzip.open
        path = path + ".gz"
    else:
        opener = open
    with opener(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def _lfs_pointer(path):
    """True when path is an unmaterialised Git LFS pointer (the
    176 MB events packet is absent locally, present in CI)."""
    try:
        with open(path, "rb") as fh:
            return fh.read(64).startswith(
                b"version https://git-lfs.github.com/spec/v1")
    except OSError:
        return False


class TestGoldenMasterCorpus(unittest.TestCase):
    # Test-change-reason: the corpus and golden_master.py are
    # tracked in this repo, not VM-only fixtures. The old
    # requires_path skip turned a sparse checkout (which
    # excludes files/golden_master) into a silent green with
    # zero golden proof. Missing corpus now fails fast naming
    # the cause; the full-checkout run is the proof, and no
    # hash in this file changes.
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        missing = [path for path, ok in (
            (CORPUS, os.path.isdir(CORPUS)),
            (GOLDEN, os.path.isfile(GOLDEN))) if not ok]
        if missing:
            raise AssertionError(
                "golden corpus missing: %s. This is tracked "
                "repo content, not a VM fixture, so it is not "
                "skipped. A sparse checkout excluding "
                "files/golden_master cannot prove the golden "
                "master; run this module in a full checkout."
                % ", ".join(missing))
    @requires_fixture("runs_2026_12_01")
    @unittest.skipIf(
        _lfs_pointer(os.path.join(CORPUS, "inputs", "events.json")),
        "golden events packet is an unmaterialised LFS pointer "
        "locally; manifest hashes run where LFS is present (CI)")
    def test_manifest_hashes_match(self):
        """(a) Every corpus file hashes to its manifest entry."""
        manifest = load_json(os.path.join(CORPUS, "manifest.json"))
        # v7: promoted 11 Dec 2026 after the Batch A board gate
        # (F-310; validator R27 adds 98 FAILs, frozen validate output
        # 120 FAIL -> 218 FAIL) and the verify_board.py power de-vig
        # (5 DNB/DC legs' re-derived values move, verify summary
        # unchanged; see promotion_log.json); the board hash is
        # unchanged by the promote.
        # v6: promoted 5 Dec 2026 after the F-212 C1 weight change
        # (validator R22 0.30/0.30 -> 0.40/0.20; 5 FAIL -> 120 FAIL).
        # v17: 25 Dec full words floor label wording only,
        # counts unchanged, see promotion_log.json.
        # v18: 25 Dec Double Chance combined cover stamp wording
        # from Peter narrow exception approval, validator output
        # text changed, counts and board hash unchanged, see
        # promotion_log.json.
        # v19: 29 Dec R34 grading preflight landed in
        # validate_board, frozen validate output promoted,
        # board hash unchanged, see promotion_log.json.
        self.assertEqual(manifest["master_version"], "v19")
        self.assertEqual(manifest["frozen_gate_status"]["board_hash"],
                         FROZEN_BOARD_HASH)
        for rel, entry in manifest["files"].items():
            p = os.path.join(CORPUS, rel)
            self.assertTrue(os.path.isfile(p), "missing corpus file %s" % rel)
            self.assertEqual(sha256_file(p), entry["sha256"],
                             "hash changed for %s" % rel)
        # The copied events packet is byte-identical to the live source.
        self.assertEqual(
            sha256_file(os.path.join(CORPUS, "inputs", "events.json")),
            sha256_file(os.path.join(RUN_DIR, "events.json")))

    def test_frozen_outputs_pin_known_failures(self):
        """(b) The master pins the corrected board's FAILING outputs (M3):
        validate 218 FAIL / 21 WARN, verify ENGINE_MISMATCH 24/13/3/0.
        A master that claimed this board was clean would be a lie.
        (v9: was 356 FAIL / 21 WARN before F-350/F-351 (Peter-approved
        12 Dec 2026) — R27 now also FAILs the 123 unlabelled
        no_story_pick selections and 21 more raw_edge_quarantine
        (label line 25->10pts); 500 FAIL / 21 WARN, R27 113->257.
        v8 added the F-326/F-331 R27-raw/R29 findings, 218->356.)
        (v7: was 120 FAIL / 21 WARN before the Batch A board gate
        (F-310, landed 11 Dec 2026) — validator rule R27 now FAILs the
        98 shipped selections that violate the board gate: 92
        negative_value_edge, 4 below_confidence_floor, 2
        raw_edge_quarantine; the 5 known failures below are still
        present among the 218. The same promotion re-pinned
        verify_board.py's power de-vig DNB/DC re-derivation on 5 legs;
        the verify summary below is unchanged.)
        (v6: was 5 FAIL / 21 WARN before the F-212 C1 weight change,
        landed 5 Dec 2026 — the validator's R22 recomputation moved
        from 0.30/0.30 to the Peter-approved 0.40/0.20, so the frozen
        board (built with old weights) now fails R22 on 115 verdicts;
        the 5 known failures below are still present among the 120.)
        (v5: was 23/14/3/0 before the D25 fix, landed 3 Dec 2026 —
        fixtures without an explicit matches cell now re-derive via
        halves instead of the pts/ppg-derived xG path.)
        (v3: was 2 FAIL / 24 WARN before the NE6 fix-8 R11 phantom
        backstop, landed 2 Dec 2026.)"""
        validate_txt = read_text(os.path.join(
            CORPUS, "outputs_frozen", "validate_v6_corrected.stdout.txt"))
        # Test-change-reason: v16 promotion, 24 Dec 2026. Peter
        # discarded the clean floor as a fence, so the 50
        # per-leg R31 clean-gate FAILs on this frozen board
        # are replaced by 2 summary FAILs naming legs below
        # the former clean floor shipped without the below
        # clean floor label, in the full words pull request
        # 1121 gave that label and the v17 promotion on
        # 25 Dec 2026 recorded. Net 657 to 609 FAIL, WARN
        # unchanged at 33, verify output and board hash
        # unchanged by either promotion.
        # Test-change-reason: v19 promotion, 29 Dec 2026. R34
        # grading preflight adds 13 FAIL and 1 WARN on this
        # frozen board. Net 609 to 622 FAIL, WARN 33 to 34,
        # verify output and board hash unchanged.
        self.assertIn("124 verdicts checked, 622 FAIL, 34 WARN", validate_txt)
        fails = [ln for ln in validate_txt.splitlines()
                 if ln.strip().startswith("FAIL ")]
        self.assertEqual(len(fails), 622, fails)
        r27 = [f for f in fails if " FAIL R27 " in f]
        self.assertEqual(len(r27), 257, r27)  # v11: probability-truth findings moved R27 to R31 parity (100 R31)
        for known in KNOWN_FAILS:
            self.assertTrue(any(known in f for f in fails),
                            "known failure not pinned: %s" % known)
        self.assertIn("RESULT: FAIL", validate_txt)
        verify = load_json(os.path.join(
            CORPUS, "outputs_frozen", "verify_v6_corrected.json"))
        self.assertEqual(verify["result"], "ENGINE_MISMATCH")
        self.assertEqual(verify["summary"], {
            "legs": 40, "agree": 24, "mismatch": 13, "unverifiable": 3,
            # v2: C1 renamed safety_drops -> safety_withheld (count still 0).
            "safety_withheld": 0,
            "mismatch_rate": 0.35135135135135137})
        self.assertEqual(verify["board_hash"], FROZEN_BOARD_HASH)
        self.assertIn("sr:match:73932810", verify["mismatch_list"])  # FCSB
        swaps = load_json(os.path.join(
            CORPUS, "outputs_frozen", "verifier_swaps_2026-12-01.json"))
        self.assertEqual(swaps["swaps"], [])
        self.assertEqual(swaps["swap_engine"], "not_built")
        # And the buggy v6 transcript next to it is DIFFERENT (17 FAIL) —
        # proof the v6 board was not pinned.
        v6_txt = read_text(os.path.join(
            CORPUS, "outputs_frozen", "validate_v6_NOT_PINNED.stdout.txt"))
        self.assertIn("17 FAIL, 27 WARN", v6_txt)
        self.assertNotEqual(v6_txt, validate_txt)

    def test_no_under_in_frozen_board(self):
        """(e) Rule 17: no Under-direction selection in the frozen board."""
        validate_txt = read_text(os.path.join(
            CORPUS, "outputs_frozen", "validate_v6_corrected.stdout.txt"))
        self.assertNotIn("R17 ", validate_txt)
        verdicts = load_json(os.path.join(
            CORPUS, "inputs", "verdicts_v6_corrected.json"))
        for x in verdicts:
            if x.get("verdict") != "SELECTION":
                continue
            outcome = str(x.get("outcome") or "")
            market = str(x.get("market") or "")
            self.assertFalse(
                outcome.startswith("Under"),
                "Under-direction outcome in frozen board: %s" % x.get("eventId"))
            self.assertFalse(
                market == "Both Halves Under 1.5" and outcome == "Yes",
                "Both Halves Under selection in frozen board: %s"
                % x.get("eventId"))

    def test_no_removal_invariant_on_frozen_board(self):
        """(f) C1 12.3: output verdict count == input verdict count; every
        slip leg is a verdict; Top 10 is a subset of Top 40."""
        verdicts = load_json(os.path.join(
            CORPUS, "inputs", "verdicts_v6_corrected.json"))
        slips = load_json(os.path.join(
            CORPUS, "inputs", "slips_v6_corrected.json"))
        self.assertEqual(len(verdicts), 124)
        by_id = {x["eventId"] for x in verdicts}
        top10 = [l["eventId"] for l in slips["top_10"]["legs"]]
        top40 = [l["eventId"] for l in slips["top_40"]["legs"]]
        self.assertEqual(len(top10), 10)
        self.assertEqual(len(top40), 40)
        self.assertTrue(set(top10) <= set(top40))
        for eid in top10 + top40:
            self.assertIn(eid, by_id, "slip leg with no verdict: %s" % eid)
        # The 40-leg ceiling holds on the frozen slips (40 is a ceiling,
        # and the frozen Top 40 sits exactly on it).
        self.assertLessEqual(len(top40), 40)

    @unittest.skipUnless(RUN_E2E, "GOAT_GOLDEN_E2E=0 (slow end-to-end test)")
    @requires_fixture("live_files")
    @unittest.skipIf(
        _lfs_pointer(os.path.join(CORPUS, "inputs", "events.json")),
        "golden events packet is an unmaterialised LFS pointer "
        "locally; byte-for-byte check runs where LFS is present (CI)")
    def test_reproduce_byte_for_byte(self):
        """(c) The live gate reproduces the frozen outputs byte-for-byte,
        verify run twice (C1 12.3). Slow (~2.5 min): the gate parses the
        176 MB events packet three times."""
        # Test-change-reason: the frozen corpus is the flag-OFF
        # canonical board (run_tests.py strips rollout flags); with
        # GOAT_PHASE* exported the validator adds 5 FAILs and the
        # master fails on ambient state, not behaviour. Run the gate
        # subprocess hermetically, as the as-of scenario already does.
        # No promote: the corpus and hashes stay untouched.
        r = run([sys.executable, GOLDEN, "check",
                 "--live-files", LIVE_FILES],
                env=_clean_subprocess_env())
        self.assertEqual(r.returncode, 0,
                         "golden master check failed:\n%s\n%s"
                         % (r.stdout, r.stderr))
        self.assertIn("GOLDEN MASTER: PASS", r.stdout)
        self.assertIn(FROZEN_BOARD_HASH, r.stdout)

    @unittest.skipUnless(RUN_E2E, "GOAT_GOLDEN_E2E=0 (slow end-to-end test)")
    def test_mutation_fails_master_with_named_diff(self):
        """(d) MUTATION TEST: flip one Top-40 leg's odds in a temp copy of
        the corpus. The master must FAIL and the diff must name the
        board_hash (the tripwire that covers every verdict + slip).
        The temp corpus is built from SYMLINKS to the frozen files (plus
        one real copy: the mutated verdicts file) — /tmp is a small tmpfs
        and a full copy of the 176 MB events packet does not fit in it."""
        with tempfile.TemporaryDirectory(prefix="goat_golden_mut_") as td:
            corpus = os.path.join(td, "corpus")
            for dirpath, _dirnames, filenames in os.walk(CORPUS):
                rel = os.path.relpath(dirpath, CORPUS)
                target_dir = corpus if rel == "." else os.path.join(corpus, rel)
                os.makedirs(target_dir, exist_ok=True)
                for name in filenames:
                    os.symlink(os.path.join(dirpath, name),
                               os.path.join(target_dir, name))
            verdicts_p = os.path.join(corpus, "inputs",
                                      "verdicts_v6_corrected.json")
            verdicts = load_json(verdicts_p)
            target = next(x for x in verdicts
                          if x["eventId"] == "sr:match:73932810")  # FCSB
            self.assertEqual(target["odds"], 1.05)
            target["odds"] = 1.50  # the mutation: a behaviour change
            os.unlink(verdicts_p)  # replace the symlink with a real file
            with open(verdicts_p, "w", encoding="utf-8") as fh:
                json.dump(verdicts, fh)
            # --skip-manifest: the manifest hash SHOULD fail on the mutated
            # file; what this test proves is that the GATE-output
            # comparison also fails, with a named diff.
            r = run([sys.executable, GOLDEN, "check", "--corpus", corpus,
                     "--live-files", LIVE_FILES, "--skip-manifest"],
                    env=_clean_subprocess_env())
            self.assertNotEqual(r.returncode, 0,
                                "master PASSED on a mutated board — it is not "
                                "a behaviour-lock:\n%s" % r.stdout)
            self.assertIn("GOLDEN MASTER: FAIL", r.stdout)
            self.assertIn("board_hash", r.stdout,
                          "diff did not name the board_hash tripwire:\n%s"
                          % r.stdout)

    def test_compare_names_a_validate_diff(self):
        """(d, fast unit half) A one-line change in fresh validate stdout
        is reported as a named DIFF by the compare path, without running
        the gate: mutate the frozen transcript in memory via check()'s
        helpers by pointing it at a temp corpus whose frozen validate
        output differs from a fresh run is covered end-to-end above; here
        we assert the diff renderer itself names the file and the line."""
        # Test-change-reason: load by file path, never by module
        # name. A sys.path import can resolve a different
        # golden_master from an ambient directory and prove the
        # wrong file; the tracked script at GOLDEN is the proof.
        spec = importlib.util.spec_from_file_location(
            "golden_master_e7", GOLDEN)
        gm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gm)
        frozen = b"validate_board: 124 verdicts checked, 2 FAIL, 24 WARN\n  FAIL R25 X\n"
        fresh = (b"validate_board: 124 verdicts checked, 2 FAIL, 24 WARN\n"
                 b"  FAIL R25 X\n  FAIL R17 Y: Under-direction selection\n")
        diff = gm._unified_diff("validate_v6_corrected.stdout.txt",
                                frozen, fresh)
        self.assertIn("R17 Y", diff)
        self.assertIn("frozen/validate_v6_corrected.stdout.txt", diff)

    def test_promote_refuses_without_reason(self):
        """(g) promote is a reviewed step: no reason => exit 2, and the
        frozen outputs are untouched."""
        before = {rel: sha256_file(os.path.join(CORPUS, rel))
                  for rel in ("outputs_frozen/validate_v6_corrected.stdout.txt",
                              "outputs_frozen/verify_v6_corrected.json")}
        r = run([sys.executable, GOLDEN, "promote",
                 "--live-files", LIVE_FILES],
                env=_clean_subprocess_env())
        self.assertEqual(r.returncode, 2)
        self.assertIn("--reason", r.stdout)
        after = {rel: sha256_file(os.path.join(CORPUS, rel)) for rel in before}
        self.assertEqual(before, after, "promote touched frozen outputs")


def _local_import_closure(root, entry="validate_board"):
    """Every module beside validate_board.py that it can import,
    directly or through a staged dependency, lazy imports included.
    The hand-kept staging list this replaces went stale each time
    the chain grew (R32 goat_merge on 15 Dec, metric_definitions
    via story_gate/data_honesty after that): an unstaged module
    resolves from the ambient PYTHONPATH or not at all, so the
    patched copy's verdict depended on the caller's environment
    and on which modules ran before it in the suite shard
    (16 Dec suite: this test failed in shard order, passed alone).
    Deriving the closure from the sources keeps the staged copy
    faithful whatever path the board takes."""
    seen, stack = set(), [entry]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        path = os.path.join(root, name + ".py")
        if not os.path.isfile(path):
            continue
        seen.add(name)
        with open(path, encoding="utf-8", errors="replace") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                stack.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module \
                    and node.level == 0:
                stack.append(node.module.split(".")[0])
    return sorted(seen)


def _stage_validate_board(td):
    """Copy validate_board.py and its full local import closure
    into td as one consistent snapshot. A live sync landing
    mid-copy would stage a mixed pair (new validator, old gate)
    and fail for a reason that is not the behaviour under test,
    so source hashes are checked across the copy and the staging
    retries while the live tree is moving."""
    data_files = ("corners_proof.json", "league_goals_registry.json")
    for _attempt in range(3):
        names = [n + ".py" for n in _local_import_closure(LIVE_FILES)]
        names += [d for d in data_files
                  if os.path.isfile(os.path.join(LIVE_FILES, d))]
        before = {n: sha256_file(os.path.join(LIVE_FILES, n))
                  for n in names}
        for n in names:
            shutil.copy(os.path.join(LIVE_FILES, n), os.path.join(td, n))
        after = {n: sha256_file(os.path.join(LIVE_FILES, n))
                 for n in names}
        copied = {n: sha256_file(os.path.join(td, n)) for n in names}
        if before == after == copied:
            return names
    raise AssertionError(
        "live validate_board chain kept changing while staging; "
        "no consistent snapshot could be copied")


def _clean_subprocess_env():
    """Environment for the validator subprocesses: no GOAT_ flags
    leaked by an earlier test in the shard, no ambient PYTHONPATH
    offering a stale copy of an unstaged module, and no bytecode
    writes into the live tree from the unpatched run."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GOAT_")
           and k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _asof_scenario(td):
    """Stage, patch and run the --as-of scenario; returns
    (dry_run, patch, r1, r2, r3, r4) subprocess results."""
    _stage_validate_board(td)
    patched = os.path.join(td, "validate_board.py")
    env = _clean_subprocess_env()
    dry = run(["patch", "-p1", "--dry-run", "-i", PATCH],
              cwd=td, env=env)
    applied = run(["patch", "-p1", "-i", PATCH], cwd=td, env=env)
    verdicts = [{"eventId": "sr:match:1", "home": "A", "away": "B",
                 "league": "Test", "verdict": "NO_BET",
                 "no_bet_reason_code": "kicked_off",
                 "no_bet_reason": "kicked off",
                 "kickoff_wat": "2026-12-01 10:00:00+01:00"}]
    events = [{"eventId": "sr:match:1", "home": "A", "away": "B",
               "league": "Test",
               "kickoff_wat": "2026-12-01 10:00:00+01:00"}]
    v_path = os.path.join(td, "v.json")
    e_path = os.path.join(td, "e.json")
    with open(v_path, "w", encoding="utf-8") as fh:
        json.dump(verdicts, fh)
    with open(e_path, "w", encoding="utf-8") as fh:
        json.dump(events, fh)

    def run_patched(as_of):
        return run([sys.executable, "-u", patched, v_path,
                    "--events", e_path, "--as-of", as_of],
                   cwd=td, env=env)
    r1 = run_patched("2026-12-01T09:00:00+01:00")
    r2 = run_patched("2026-12-01T09:00:00+01:00")
    r3 = run_patched("2026-12-01T11:00:00+01:00")
    r4 = run([sys.executable, "-u",
              os.path.join(LIVE_FILES, "validate_board.py"),
              v_path, "--events", e_path,
              "--as-of", "2026-12-01T09:00:00+01:00"],
             cwd=td, env=env)
    return dry, applied, r1, r2, r3, r4


class TestAsofPatch(unittest.TestCase):
    @requires_fixture("live_files")
    def test_patch_applies_and_pins_wall_clock(self):
        """(h) The staged patch applies cleanly to a temp copy of the live
        validate_board.py, and --as-of makes the kicked_off cross-check
        deterministic: same --as-of => identical stdout; different --as-of
        => different verdict. Unpatched code rejects --as-of (exit 2)."""
        with tempfile.TemporaryDirectory(prefix="goat_golden_patch_") as td:
            dry, applied, r1, r2, r3, r4 = _asof_scenario(td)
            self.assertEqual(dry.returncode, 0,
                             "patch dry-run failed:\n%s\n%s"
                             % (dry.stdout, dry.stderr))
            self.assertEqual(applied.returncode, 0,
                             applied.stdout + applied.stderr)
            self.assertEqual(r1.stdout, r2.stdout,
                             "same --as-of gave different output, "
                             "not deterministic:\n%s\n%s"
                             % (r1.stdout + r1.stderr,
                                r2.stdout + r2.stderr))
            self.assertEqual(r1.returncode, 1,  # kickoff in the future
                             r1.stdout + r1.stderr)
            self.assertIn("reference time 2026-12-01T09:00:00+01:00",
                          r1.stdout)
            self.assertEqual(r3.returncode, 0,  # kickoff in the past
                             r3.stdout + r3.stderr)
            self.assertNotEqual(r1.stdout, r3.stdout)
            self.assertEqual(r4.returncode, 2, r4.stdout + r4.stderr)
            self.assertIn("unknown option --as-of", r4.stdout)

    @requires_fixture("live_files")
    def test_asof_scenario_ignores_ambient_state(self):
        """(h2) Order contamination guard: the scenario must give the
        same verdicts when the shard has leaked state into the
        process: a PYTHONPATH offering broken stale copies of chain
        modules, rollout flags set, and a foreign working directory.
        Before the hermetic staging fix, the unstaged
        metric_definitions resolved from that PYTHONPATH and the
        patched copy died before printing its reference time."""
        import unittest.mock as mock
        with tempfile.TemporaryDirectory(prefix="goat_golden_hostile_") as hd:
            for name in ("metric_definitions.py", "claims_policy.py",
                         "promotion_bars.py"):
                with open(os.path.join(hd, name), "w",
                          encoding="utf-8") as fh:
                    fh.write("raise RuntimeError('stale ambient copy')\n")
            old_cwd = os.getcwd()
            try:
                os.chdir(hd)
                with mock.patch.dict(os.environ, {
                        "PYTHONPATH": hd,
                        "GOAT_PHASE2_STORY_FIRST": "1",
                        "GOAT_PHASE7_OBJECTIVE": "1"}):
                    with tempfile.TemporaryDirectory(
                            prefix="goat_golden_patch_") as td:
                        dry, applied, r1, r2, r3, r4 = _asof_scenario(td)
            finally:
                os.chdir(old_cwd)
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            self.assertEqual(applied.returncode, 0,
                             applied.stdout + applied.stderr)
            self.assertEqual(r1.returncode, 1, r1.stdout + r1.stderr)
            self.assertEqual(r1.stdout, r2.stdout)
            self.assertIn("reference time 2026-12-01T09:00:00+01:00",
                          r1.stdout)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertEqual(r4.returncode, 2, r4.stdout + r4.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
