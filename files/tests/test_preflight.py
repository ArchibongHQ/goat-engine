"""Tests for preflight.py — one test per check / failure mode. All
fixtures are temp dirs built from copies of the real repo files (never
the live files dir, never a real run folder). The seeded-fault tests
are the proof pre-flight catches each failure class before the 03:44
gate would have to."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import preflight as pf  # noqa: E402


def _copy_manifest_set(src_dir, dst_dir):
    manifest = pf.load_json(os.path.join(FILES, "gate_modules_manifest.json"))
    names = list(manifest["modules"]) + list(manifest["import_closure"])
    for name in names:
        dst = os.path.join(dst_dir, name)
        # Phase 5: the verifier family lives under engine/ — the
        # manifest carries engine/ paths, so create the subdir.
        os.makedirs(os.path.dirname(dst) or dst_dir, exist_ok=True)
        shutil.copy2(os.path.join(FILES, name), dst)


class PreflightCase(unittest.TestCase):
    def setUp(self):
        # Three copies of the gate-module tree (~8.7MB) per test: the
        # cleanup is registered before anything can fail, or every run
        # leaks ~87MB into the 512M /tmp tmpfs (14 Dec 2026 fill-up).
        self.tmp = tempfile.mkdtemp(prefix="goat-preflight-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = os.path.join(self.tmp, "repo")
        self.live = os.path.join(self.tmp, "live")
        self.run = os.path.join(self.tmp, "2026-12-10")
        for d in (self.repo, self.live, self.run):
            os.makedirs(d)
        for name in ("run_checklist.json", "slips_config.json",
                     "run_checklist.py", "gate_modules_manifest.json",
                     "generate_checklist_template.py"):
            shutil.copy2(os.path.join(FILES, name), os.path.join(self.repo, name))
            shutil.copy2(os.path.join(FILES, name), os.path.join(self.live, name))
        _copy_manifest_set(FILES, self.repo)
        _copy_manifest_set(FILES, self.live)
        _copy_manifest_set(FILES, self.run)
        # The hypothesis registry seed is committed to the repo (and
        # synced live) at karpathy-loop/hypothesis_registry.json, so a
        # clean-tree fixture must carry it: without the copy check (g)
        # SKIPs and the clean tree never proves the registry validates.
        for d in (self.repo, self.live):
            dst = os.path.join(d, "karpathy-loop",
                               "hypothesis_registry.json")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(FILES, "karpathy-loop",
                                      "hypothesis_registry.json"), dst)
        # A consistent early-pass picture: one early fixture, flagged.
        with open(os.path.join(self.run, "fixtures.json"), "w") as f:
            json.dump([{"eventId": "sr:match:77435264", "early_pass_done": True},
                       {"eventId": "sr:match:1", "early_pass_done": False}], f)
        with open(os.path.join(self.run, "early_verdicts.json"), "w") as f:
            json.dump({"verdicts": [{"eventId": "sr:match:77435264"}]}, f)

    def _faults(self, checks):
        return [n for c in checks if c.status == "FAIL" for n in c.notes]

    def test_clean_tree_passes(self):
        # (l) temp guard reads the live disk, so pin its verdict here:
        # a filling system temp on the day must not redden a clean tree.
        # Its own thresholds are proven in test_temp_guard.py.
        import temp_guard
        import unittest.mock
        healthy = {"status": "PASS", "notes": ["pinned healthy"],
                   "system_tmp_pct": 10.0, "goat_free_mb": 50000}
        with unittest.mock.patch.object(temp_guard, "preflight_verdict",
                                        return_value=healthy):
            checks = pf.run_all(self.run, self.live, self.repo, env={})
        # (h) SHA gate SKIPs with no recorded release — never a PASS.
        # (g) registry PASSes: the seed is in the repo, so a clean tree
        # carries it and validates it; a SKIP here means the fixture
        # (or the repo) lost the registry, not a clean tree.
        self.assertEqual([c.status for c in checks],
                         ["PASS"] * 5 + ["SKIP"] + ["PASS"] * 5,  # +(j) slice 3, +(k) slice D, +(l) temp guard
                         self._faults(checks))

    def test_corrupt_registry_fails_naming_it(self):
        """Seeded fault: the live registry loses its hypotheses list —
        pre-flight FAILs check (g) naming the registry, proving the
        clean-tree PASS above is validation, not absence."""
        path = os.path.join(self.live, "karpathy-loop",
                            "hypothesis_registry.json")
        with open(path, "w") as f:
            json.dump({"hypotheses": "not-a-list"}, f)
        checks = pf.run_all(self.run, self.live, self.repo, env={})
        by_name = {c.name: c for c in checks}
        reg = by_name["(g) hypothesis registry validates"]
        self.assertEqual(reg.status, "FAIL", reg.notes)
        self.assertTrue(any("hypotheses" in n for n in reg.notes),
                        reg.notes)

    def test_stale_template_fails_naming_it(self):
        """Seeded fault (F-257 shape): live template says one fewer
        slip than the config approves — pre-flight fails fast naming
        it. The count is derived from the template itself (12 at the
        time of writing), never hardcoded: the template moved 10 -> 11
        -> 12 as slips were approved, and a hardcoded seed silently
        becomes a no-op when the count moves again."""
        import re
        path = os.path.join(self.live, "run_checklist.json")
        tpl = json.load(open(path))
        sb = next(i for i in tpl["items"] if i["id"] == "slip-build")
        m = re.search(r"(\d+) categories", sb["title"])
        self.assertIsNotNone(m, sb["title"])
        n = int(m.group(1))
        sb["title"] = sb["title"].replace(
            "%d categories" % n, "%d categories" % (n - 1))
        sb["verify"] = sb["verify"].replace(
            "approved %d (" % n, "approved %d (" % (n - 1))
        json.dump(tpl, open(path, "w"))
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("slip-build" in f and str(n - 1) in f
                            for f in faults), faults)

    def test_drifted_file_fails_naming_it(self):
        """Seeded fault (F-262 shape): live goat_merge.py edited after
        the repo copy — pre-flight names the drifted file."""
        with open(os.path.join(self.live, "goat_merge.py"), "a") as f:
            f.write("\n# live-only hotfix, never merged to main\n")
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("goat_merge.py" in f and "drift" in f.lower()
                            for f in faults), faults)

    def test_guard_files_are_in_manifest(self):
        """Slice B guards: verifier agent, fix loop, Feeling Lucky
        builder and sender, preflight and withheld emitter must be
        manifest files, or live drift in them is invisible to
        checks (b) and (h) and the early pass ships on stale code."""
        manifest = pf.load_json(os.path.join(
            FILES, "gate_modules_manifest.json"))
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        for name in ("verifier_agent.py", "verifier_agent_audit.py",
                     "verifier_fixloop.py", "build_feeling_lucky.py",
                     "send_feeling_lucky.py", "preflight.py",
                     "emit_withheld.py"):
            self.assertIn(name, names)

    def test_release_drift_message_names_agreeing_trees(self):
        """When live and repo digests agree with each other but not
        the recorded release, the fault is a stale release record,
        not disagreeing trees. The message must say so."""
        with open(os.path.join(self.live, "release_sha.json"), "w") as f:
            json.dump({"sha": "0" * 40, "manifest_digest": "1" * 64}, f)
        checks = pf.run_all(self.run, self.live, self.repo,
                            env={"GOAT_SHA_GATE": "refuse"})
        sha = [c for c in checks if c.name.startswith("(h)")][0]
        self.assertEqual(sha.status, "FAIL", sha.notes)
        self.assertFalse(any("checkout and live disagree" in n
                             for n in sha.notes), sha.notes)
        self.assertTrue(any("record a new release" in n
                            for n in sha.notes), sha.notes)

    def test_missing_run_module_fails_naming_it(self):
        """Seeded fault (F-263 shape): xg_fetcher.py missing from the
        run folder — the import check names it."""
        os.unlink(os.path.join(self.run, "xg_fetcher.py"))
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("xg_fetcher" in f for f in faults), faults)

    def test_missing_verifier_params_fails_naming_it(self):
        os.unlink(os.path.join(self.live, "verifier_params.json"))
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("verifier_params.json" in f for f in faults),
                        faults)

    def test_early_pass_flag_mismatch_fails_naming_fixture(self):
        """Seeded fault (F-256 shape): the early-pass DIMAYOR fixture
        flagged early_pass_done=false — pre-flight names the eventId."""
        path = os.path.join(self.run, "fixtures.json")
        fx = json.load(open(path))
        fx[0]["early_pass_done"] = False
        json.dump(fx, open(path, "w"))
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("sr:match:77435264" in f for f in faults), faults)

    def test_share_code_literal_in_note_fails_naming_it(self):
        """Seeded fault (F-257 second instance): the Overnight note
        carries the stale code S4J5NU — pre-flight names the token."""
        path = os.path.join(self.repo, "slips_config.json")
        cfg = json.load(open(path))
        for cat in cfg["categories"]:
            if cat["name"] == "overnight":
                cat["note"] += " The delivered Overnight code S4J5NU stands."
        json.dump(cfg, open(path, "w"))
        checks = pf.run_all(self.run, self.live, self.repo)
        faults = self._faults(checks)
        self.assertTrue(any("S4J5NU" in f for f in faults), faults)

    def test_unsynced_run_folder_skips_import_check_not_fail(self):
        """Ordering (14 Dec 2026): cron runs preflight FIRST on a fresh
        folder sync has not populated — none of the F-263 set present
        is SKIP (deferred), never FAIL. Partial set still FAILs (see
        test_missing_run_module_fails_naming_it)."""
        fresh = os.path.join(self.tmp, "2026-12-15")
        os.makedirs(fresh)
        checks = pf.run_all(fresh, self.live, self.repo)
        by_name = {c.name: c for c in checks}
        d = by_name["(d) gate-module imports (F-263 set)"]
        self.assertEqual(d.status, "SKIP", d.notes)
        self.assertTrue(any("unsynced" in n for n in d.notes), d.notes)
        self.assertNotIn("FAIL", [c.status for c in checks])

    def test_no_run_dir_skips_run_checks_not_fail(self):
        checks = pf.run_all(None, self.live, self.repo)
        by_name = {c.name: c for c in checks}
        self.assertEqual(by_name["(c) early-pass flag consistency"].status, "SKIP")
        self.assertNotIn("FAIL", [c.status for c in checks])

    def test_with_suite_flag_runs_suite(self):
        """--with-suite wires the suite in: a stub suite exiting 1
        fails pre-flight, exiting 0 passes it."""
        fake = os.path.join(self.tmp, "fakerepo")
        os.makedirs(os.path.join(fake, "tests"))
        stub = os.path.join(fake, "tests", "run_tests.py")
        with open(stub, "w") as f:
            f.write("import sys; print('stub suite ran'); sys.exit(1)\n")
        c = pf.check_suite(fake)
        self.assertEqual(c.status, "FAIL")
        with open(stub, "w") as f:
            f.write("import sys; print('stub suite ran'); sys.exit(0)\n")
        c = pf.check_suite(fake)
        self.assertEqual(c.status, "PASS")

    def test_main_exit_codes(self):
        self.assertEqual(pf.main(["--run-dir", self.run, "--live-dir", self.live,
                                  "--repo-dir", self.repo]), 0)
        with open(os.path.join(self.live, "goat_merge.py"), "a") as f:
            f.write("\n# drift\n")
        self.assertEqual(pf.main(["--run-dir", self.run, "--live-dir", self.live,
                                  "--repo-dir", self.repo]), 1)


if __name__ == "__main__":
    unittest.main()
