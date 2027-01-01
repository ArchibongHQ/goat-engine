#!/usr/bin/env python3
"""D-70 tests — stage the run-folder support files at run start.

The 9 Dec run folder held goal_verifier.py and tier1_ratings.py but no
goat_scoring.py / goat_pricing.py, so the verifier died from the run
folder with ``ModuleNotFoundError: goat_scoring`` and had to run from
the live files dir instead. The 10 Dec folder only had the chain files
because someone copied them by hand mid-run. stage_run_chain.py is the
run-start step that stages the full support set on purpose, every day.

The staged set is four files (see stage_run_chain.py's docstring for
the evidence behind each one): goat_scoring.py, goat_pricing.py,
model_core.py, xg_provenance.py. The last two are the extension over
the D-70 item's two named files: tier1_ratings.py hard-imports
model_core, and model_core hard-imports xg_provenance at module top
level — staging the first two without the last two just moves the
ModuleNotFoundError.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import hashlib
import json
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


stage_run_chain = _load(
    "stage_run_chain", os.path.join(FILES, "stage_run_chain.py")
)

# The verifier + ratings modules that already reach the run folder
# (the 9 Dec folder held all of these). The four support files are
# deliberately NOT in this seed: that is the broken 9 Dec state.
# Phase 5 (10 Dec 2026): the verifier files live in engine/ now, so
# the seed is the engine/ package dir plus the flat tier1_ratings.py.
SEED_MODULES = (
    "engine/goal_verifier.py",
    "engine/goat_verifier.py",
    "engine/goat_verifier_swap.py",
    "engine/goat_verifier_market_model.py",
    "engine/goat_verifier_poolweight.py",
    "engine/goat_verifier_rederive.py",
    "engine/goat_verifier_withheld.py",
    "engine/goat_verifier_void.py",
    "engine/goal_verifier_evidence.py",
    "engine/goal_verifier_story.py",
    "engine/phase5_checks.py",
    "engine/__init__.py",
    "tier1_ratings.py",
)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def _clean_env():
    # Isolated import: no PYTHONPATH, no user site, cwd is sys.path[0].
    return {"PATH": os.environ.get("PATH", "")}


def _import_in_dir(code, cwd):
    # No -I flag: `python3 -c` puts the cwd ('') first on sys.path,
    # which is exactly the run-folder-only layout under test. The
    # clean env (PATH only, no PYTHONPATH) keeps anything else out.
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=cwd,
        env=_clean_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )


class TestStageRunChainD70(unittest.TestCase):
    def _fake_files_dir(self, parent, contents=None):
        src = os.path.join(parent, "src")
        os.makedirs(src)
        for name in stage_run_chain.STAGE_FILES:
            body = (contents or {}).get(
                name, ("# fake %s\nVALUE = %r\n" % (name, name)).encode()
            )
            with open(os.path.join(src, name), "wb") as fh:
                fh.write(body)
        # Test-change-reason: staging now also requires the imported
        # Oracle tree beside the flat files and fails closed without
        # it. The fake files dir therefore carries a one file tree,
        # so the flat file behaviour stays under test at the same
        # strength and the tree staging is asserted exactly.
        # The calibration freeze runs the real module against the
        # real scoring table, so those two staged files carry real
        # bytes in the fake tree. Every other staged file stays a
        # fake, and the byte identical assertions are unchanged.
        for name in ("calibration_freeze.py", "goat_scoring.py"):
            with open(os.path.join(FILES, name), "rb") as fh:
                body = fh.read()
            with open(os.path.join(src, name), "wb") as fh:
                fh.write(body)
        oracle = os.path.join(src, "oracle_imported")
        os.makedirs(oracle)
        with open(os.path.join(oracle, "MANIFEST.json"), "wb") as fh:
            fh.write(b'{"fake": true}\n')
        # Test-change-reason: staging also requires the verbatim
        # oracle_xg and oracle_full trees and fails closed without
        # them; fake one-file trees keep flat-file assertions exact.
        for tree in ("oracle_xg", "oracle_full"):
            os.makedirs(os.path.join(src, tree))
            with open(os.path.join(src, tree, "HASH_MANIFEST.json"), "wb") as fh:
                fh.write(b'{"fake": true}\n')
        return src

    def test_board_emit63_stages_with_chain(self):
        # 1 Jan 2027: slip_builder hard imports board_emit63 for
        # the exactly 63 ordered board rows. It was in the gate
        # module manifest but missing from this staging list, so
        # a staged run folder died on import at the slips step
        # and the early suite went red. It is stdlib only, so
        # staging it closes the chain.
        self.assertIn("board_emit63.py", stage_run_chain.STAGE_FILES)

    def test_stages_all_four_files_byte_identical(self):
        self.assertIn("slim_events.py", stage_run_chain.STAGE_FILES)
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            run_dir = os.path.join(tmp, "run")
            result = stage_run_chain.stage_chain(run_dir, src)
            self.assertEqual(
                sorted(result["staged"]),
                sorted(list(stage_run_chain.STAGE_FILES)
                       + ["oracle_imported/", "oracle_xg/", "oracle_full/"]),
            )
            self.assertEqual(result["already"], [])
            self.assertEqual(result["replaced"], [])
            for name in stage_run_chain.STAGE_FILES:
                self.assertEqual(
                    _sha256(os.path.join(run_dir, name)),
                    _sha256(os.path.join(src, name)),
                    name,
                )

    def test_idempotent_second_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            run_dir = os.path.join(tmp, "run")
            stage_run_chain.stage_chain(run_dir, src)
            before = {
                n: os.path.getmtime(os.path.join(run_dir, n))
                for n in stage_run_chain.STAGE_FILES
            }
            result = stage_run_chain.stage_chain(run_dir, src)
            self.assertEqual(
                sorted(result["already"]),
                sorted(list(stage_run_chain.STAGE_FILES)
                       + ["oracle_imported/", "oracle_xg/", "oracle_full/"]),
            )
            self.assertEqual(result["staged"], [])
            self.assertEqual(result["replaced"], [])
            for name in stage_run_chain.STAGE_FILES:
                self.assertEqual(
                    os.path.getmtime(os.path.join(run_dir, name)),
                    before[name],
                    name,
                )

    def test_replaces_stale_copy_with_live_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            run_dir = os.path.join(tmp, "run")
            os.makedirs(run_dir)
            with open(os.path.join(run_dir, "goat_scoring.py"), "wb") as fh:
                fh.write(b"# stale copy from an older day\n")
            result = stage_run_chain.stage_chain(run_dir, src)
            self.assertIn("goat_scoring.py", result["replaced"])
            self.assertEqual(
                _sha256(os.path.join(run_dir, "goat_scoring.py")),
                _sha256(os.path.join(src, "goat_scoring.py")),
            )

    def test_missing_source_fails_before_copying_anything(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            os.remove(os.path.join(src, "xg_provenance.py"))
            run_dir = os.path.join(tmp, "run")
            with self.assertRaises(FileNotFoundError):
                stage_run_chain.stage_chain(run_dir, src)
            # No partial staging: the run folder must stay empty.
            self.assertFalse(
                os.path.exists(run_dir)
                and os.listdir(run_dir),
                "a missing source must not leave a half-staged chain",
            )

    def test_check_mode_reports_missing_then_ok_after_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            run_dir = os.path.join(tmp, "run")
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertFalse(ok)
            # One problem per flat file plus one for the single
            # file in each fake Oracle tree (imported, xg, full).
            self.assertEqual(len(problems),
                             len(stage_run_chain.STAGE_FILES) + 3)
            stage_run_chain.stage_chain(run_dir, src)
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok)
            self.assertEqual(problems, [])

    def test_cli_check_exit_codes(self):
        script = os.path.join(FILES, "stage_run_chain.py")
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            # Test-change-reason: the staging command now freezes
            # the calibration map for the run date and fails closed
            # when the folder name carries no date, so the command
            # line proof uses a dated run folder.
            run_dir = os.path.join(tmp, "2026-12-09")
            missing = subprocess.run(
                [sys.executable, script, "--run-dir", run_dir,
                 "--files-dir", src, "--check"],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(missing.returncode, 1)
            staged = subprocess.run(
                [sys.executable, script, "--run-dir", run_dir,
                 "--files-dir", src],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(staged.returncode, 0, staged.stderr)
            self.assertIn("staged: goat_scoring.py", staged.stdout)
            ok = subprocess.run(
                [sys.executable, script, "--run-dir", run_dir,
                 "--files-dir", src, "--check"],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout)

    def test_cli_missing_source_exits_nonzero(self):
        script = os.path.join(FILES, "stage_run_chain.py")
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            os.remove(os.path.join(src, "goat_pricing.py"))
            run_dir = os.path.join(tmp, "run")
            proc = subprocess.run(
                [sys.executable, script, "--run-dir", run_dir,
                 "--files-dir", src],
                capture_output=True, text=True, timeout=60,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("FAILED", proc.stderr)

    def test_hard_gate_imports_from_run_folder_after_staging(self):
        """29 Dec 2026: build_report hard gate imports the AI Mode
        enrichment owner beside itself in the run folder. Staging
        only that one module left its caller and pipeline imports
        behind, so the staged report died on ModuleNotFoundError
        before the gate could judge. The whole owner closure now
        stages, and a ready census with generation aligned between
        census and owner job reads ready in the staged layout.
        The gate itself is unchanged and still blocks pending."""
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "run-2026-12-02")
            os.makedirs(run_dir)
            stage_run_chain.stage_chain(run_dir, FILES)
            # Positive ready fixture, not a proven empty zero
            # census: the hard gate now requires acquired
            # fixture coverage bound to its events packet, so
            # the staged run carries that record with the same
            # board date and generation this test names. The
            # gate itself is unchanged and still blocks pending.
            sys.path.insert(
                0, os.path.dirname(os.path.abspath(__file__)))
            from hard_gate_fixture import write_ready_gate
            write_ready_gate(run_dir, board_date="2026-12-02",
                             generation_id="regen-2026-12-02")
            proc = _import_in_dir(
                "from aimode_enrichment_owner import hard_gate; "
                "gate = hard_gate('.'); "
                "print(gate['ready'], gate['blockers'])",
                run_dir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("True []", proc.stdout)

    def test_verifier_and_tier1_import_from_run_folder_after_staging(self):
        """End-to-end proof with the real repo modules.

        Seed a temp dir with the exact 9 Dec run-folder state (the
        verifier + ratings modules, none of the four support files),
        show both imports fail there, stage, then show both import.
        """
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "run-2026-12-09")
            os.makedirs(run_dir)
            for name in SEED_MODULES:
                with open(os.path.join(FILES, name), "rb") as fh:
                    body = fh.read()
                dst = os.path.join(run_dir, name)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as fh:
                    fh.write(body)

            # The run folder failure, reproduced: no staged
            # support files beside the verifier. The first
            # missing module the verifier names is now the board
            # generation identity, imported before goat_scoring,
            # so that exact name is pinned here and the staged
            # import below proves the whole closure.
            before = _import_in_dir("from engine import goal_verifier", run_dir)
            self.assertNotEqual(before.returncode, 0)
            self.assertIn("ModuleNotFoundError", before.stderr)
            self.assertIn("board_generation", before.stderr)
            before_t1 = _import_in_dir("import tier1_ratings", run_dir)
            self.assertNotEqual(before_t1.returncode, 0)
            self.assertIn("ModuleNotFoundError", before_t1.stderr)

            # The fix: stage the four support files from the repo tree.
            result = stage_run_chain.stage_chain(run_dir, FILES)
            self.assertEqual(
                sorted(result["staged"]),
                sorted(list(stage_run_chain.STAGE_FILES)
                       + ["oracle_imported/", "oracle_xg/", "oracle_full/"]),
            )

            after = _import_in_dir(
                "from engine import goal_verifier; print('verifier imports')",
                run_dir,
            )
            self.assertEqual(after.returncode, 0, after.stderr)
            self.assertIn("verifier imports", after.stdout)
            after_t1 = _import_in_dir(
                "import tier1_ratings; print('tier1 imports')", run_dir
            )
            self.assertEqual(after_t1.returncode, 0, after_t1.stderr)
            self.assertIn("tier1 imports", after_t1.stdout)

    def test_oracle_xg_extras_pyc_symlink_parent_removed_and_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._fake_files_dir(tmp)
            run_dir = os.path.join(tmp, "run")
            xg = os.path.join(run_dir, "oracle_xg")
            os.makedirs(os.path.join(xg, "lib"))
            with open(os.path.join(xg, "planted.py"), "w") as fh:
                fh.write("raise SystemExit(9)")
            with open(os.path.join(xg, "lib", "x.pyc"), "wb") as fh:
                fh.write(b"planted")
            outside = os.path.join(tmp, "outside")
            os.makedirs(outside)
            with open(os.path.join(outside, "evil.py"), "w") as fh:
                fh.write("raise SystemExit(9)")
            try:
                os.symlink(outside, os.path.join(xg, "linked"))
            except (OSError, NotImplementedError):
                pass
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertFalse(ok)
            self.assertTrue(any("planted.py" in p for p in problems), problems)
            self.assertTrue(any("x.pyc" in p for p in problems), problems)
            self.assertTrue(any("linked" in p for p in problems), problems)
            with self.assertRaises(ValueError):
                stage_run_chain.stage_chain(run_dir, src)
            os.remove(os.path.join(xg, "planted.py"))
            os.remove(os.path.join(xg, "lib", "x.pyc"))
            if os.path.lexists(os.path.join(xg, "linked")):
                os.remove(os.path.join(xg, "linked"))
            stage_run_chain.stage_chain(run_dir, src)
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok, problems)


class BytecodeStagingTests(unittest.TestCase):
    """Regression tests for the staging bytecode rule.

    A ``__pycache__`` entry is accepted only when it is the cached
    bytecode of a module the tree actually stages, in the matching
    folder: ``mod.cpython-312.pyc`` beside ``mod.py``, and the same
    under ``lib/``. Bytecode for a module that is not staged, or
    staged in a different folder, is an unexpected extra file and
    is refused. A symlinked cache entry is refused even when its
    name is valid, so a link can never stand in for staged code.
    All staged trees (oracle_xg, oracle_imported and oracle_full)
    follow the same rule in stage_chain and check_chain.
    """

    TREES = ("oracle_xg", "oracle_imported", "oracle_full")

    def _src_with_modules(self, tmp):
        src = TestStageRunChainD70._fake_files_dir(self, tmp)
        for tree in self.TREES:
            root = os.path.join(src, tree)
            with open(os.path.join(root, "mod.py"), "w") as fh:
                fh.write("VALUE = 1\n")
            os.makedirs(os.path.join(root, "lib"))
            with open(os.path.join(root, "lib", "nested.py"), "w") as fh:
                fh.write("VALUE = 2\n")
        # Test-change-reason: empty-manifest refusal means a fake
        # tree holding real modules needs a truthful hash manifest,
        # in each tree shape, or staging rightly refuses it.
        for tree in ("oracle_xg", "oracle_full"):
            root = os.path.join(src, tree)
            entries = {}
            for dirpath, _dn, filenames in os.walk(root):
                for filename in filenames:
                    if filename == "HASH_MANIFEST.json":
                        continue
                    path = os.path.join(dirpath, filename)
                    with open(path, "rb") as fh:
                        entries[os.path.relpath(path, root)] = \
                            hashlib.sha256(fh.read()).hexdigest()
            if tree == "oracle_xg":
                manifest = entries
            else:
                manifest = {"files": [
                    {"path": path, "sha256": digest,
                     "bytes": os.path.getsize(os.path.join(root, path))}
                    for path, digest in sorted(entries.items())]}
            with open(os.path.join(root, "HASH_MANIFEST.json"), "w") as fh:
                json.dump(manifest, fh)
        return src

    def _pyc_name(self, stem):
        tag = sys.implementation.cache_tag or "cpython-312"
        return "%s.%s.pyc" % (stem, tag)

    def _pyc_path(self, run_dir, tree, parent, stem):
        parts = [run_dir, tree]
        if parent:
            parts.append(parent)
        parts.extend(["__pycache__", self._pyc_name(stem)])
        return os.path.join(*parts)

    def _write_pyc(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"cached-bytecode")

    def test_bytecode_purged_all_trees(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._src_with_modules(tmp)
            run_dir = os.path.join(tmp, "run")
            # Valid cache entries already in the run folder before
            # staging, at the tree root and nested under lib/.
            for tree in self.TREES:
                self._write_pyc(self._pyc_path(run_dir, tree, "", "mod"))
                self._write_pyc(
                    self._pyc_path(run_dir, tree, "lib", "nested"))
            stage_run_chain.stage_chain(run_dir, src)
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok, problems)
            self.assertEqual(problems, [])
            # A second stage with the cache still present is a
            # clean no-op, not an extra-file refusal.
            stage_run_chain.stage_chain(run_dir, src)
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok, problems)

    def test_evil_pyc_in_pycache_refused_all_trees(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._src_with_modules(tmp)
            run_dir = os.path.join(tmp, "run")
            stage_run_chain.stage_chain(run_dir, src)
            cases = []
            for tree in self.TREES:
                # Bytecode for a module the tree does not stage.
                cases.append((tree, "", "evil"))
                # Bytecode whose module is staged at the root, not
                # under lib/, so the folder does not match.
                cases.append((tree, "lib", "mod"))
            for tree, parent, stem in cases:
                with self.subTest(tree=tree, parent=parent, stem=stem):
                    path = self._pyc_path(run_dir, tree, parent, stem)
                    self._write_pyc(path)
                    try:
                        ok, problems = stage_run_chain.check_chain(
                            run_dir, src)
                        self.assertFalse(ok)
                        self.assertTrue(
                            any(self._pyc_name(stem) in p
                                and "unexpected extra" in p
                                for p in problems),
                            problems)
                        stage_run_chain.stage_chain(run_dir, src)
                        self.assertFalse(os.path.exists(path))
                    finally:
                        if os.path.lexists(path):
                            os.remove(path)
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok, problems)

    def test_symlinked_valid_pyc_refused_all_trees(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._src_with_modules(tmp)
            run_dir = os.path.join(tmp, "run")
            stage_run_chain.stage_chain(run_dir, src)
            victim = os.path.join(tmp, "victim.pyc")
            with open(victim, "wb") as fh:
                fh.write(b"victim-bytecode")
            cases = [(tree, "", "mod") for tree in self.TREES]
            cases.append(("oracle_xg", "lib", "nested"))
            for tree, parent, stem in cases:
                with self.subTest(tree=tree, parent=parent, stem=stem):
                    path = self._pyc_path(run_dir, tree, parent, stem)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    try:
                        os.symlink(victim, path)
                    except (OSError, NotImplementedError):
                        self.skipTest("symlinks not supported here")
                    try:
                        ok, problems = stage_run_chain.check_chain(
                            run_dir, src)
                        self.assertFalse(ok)
                        self.assertTrue(
                            any(self._pyc_name(stem) in p
                                and "symlink refused" in p
                                for p in problems),
                            problems)
                        stage_run_chain.stage_chain(run_dir, src)
                        self.assertFalse(os.path.lexists(path))
                    finally:
                        if os.path.lexists(path):
                            os.remove(path)
            with open(victim, "rb") as fh:
                self.assertEqual(fh.read(), b"victim-bytecode")
            ok, problems = stage_run_chain.check_chain(run_dir, src)
            self.assertTrue(ok, problems)


class EmptyManifestRefusalTests(unittest.TestCase):
    """Main empty-manifest refusal kept in the merge union."""

    def test_empty_manifest_refused_both_hash_trees(self):
        for tree in ("oracle_xg", "oracle_full"):
            with self.subTest(tree=tree), \
                    tempfile.TemporaryDirectory() as tmp:
                src = TestStageRunChainD70._fake_files_dir(self, tmp)
                with open(os.path.join(src, tree, "HASH_MANIFEST.json"),
                          "w") as fh:
                    fh.write("{}")
                with self.assertRaises(ValueError) as caught:
                    stage_run_chain.stage_chain(
                        os.path.join(tmp, "run"), src)
                self.assertIn("empty or truncated manifest",
                              str(caught.exception))
                ok, problems = stage_run_chain.check_chain(
                    os.path.join(tmp, "run"), src)
                self.assertFalse(ok)
                self.assertTrue(any("empty or truncated manifest" in p
                                    for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
