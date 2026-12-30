"""Tests for sync_run_folder.py (F-263 class: gate modules missing from the
run folder). One test per failure mode; all fixtures are temp dirs — no
live files, no run folders, no network."""
import ast
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import sync_run_folder as sync_mod  # noqa: E402


def _manifest(tmp, names):
    path = os.path.join(tmp, "manifest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"modules": names, "import_closure": []}, f)
    return path


class SyncCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.live = os.path.join(self.tmp, "live")
        self.run = os.path.join(self.tmp, "run")
        os.makedirs(self.live)
        os.makedirs(self.run)
        # Lane702 c3: sync copies release_sha.json as one named
        # extra and a missing live record fails before any
        # write, so a lawful live fixture carries one.
        with open(os.path.join(self.live, "release_sha.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"sha": "c" * 40,
                       "manifest_digest": "d" * 64}, f)

    def write_live(self, name, content="x = 1\n"):
        with open(os.path.join(self.live, name), "w", encoding="utf-8") as f:
            f.write(content)

    def test_copies_manifest_set_and_verifies_hashes(self):
        self.write_live("goat_verifier.py", "VERIFIER = True\n")
        self.write_live("verifier_params.json", "{}\n")
        m = _manifest(self.tmp, ["goat_verifier.py", "verifier_params.json"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        self.assertEqual(sorted(copied),
                         ["goat_verifier.py", "release_sha.json",
                          "verifier_params.json"])
        for name in copied:
            with open(os.path.join(self.live, name), "rb") as a, \
                    open(os.path.join(self.run, name), "rb") as b:
                self.assertEqual(hashlib.sha256(a.read()).hexdigest(),
                                 hashlib.sha256(b.read()).hexdigest())

    def test_missing_source_file_fails_naming_it(self):
        self.write_live("goat_verifier.py")
        m = _manifest(self.tmp, ["goat_verifier.py", "xg_fetcher.py"])
        ok, failures, _ = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertTrue(any("xg_fetcher.py" in f and "missing source" in f
                            for f in failures), failures)
        # The present file is still synced, so one report names every fault.
        self.assertTrue(os.path.exists(os.path.join(self.run, "goat_verifier.py")))

    def test_check_only_passes_when_in_sync(self):
        self.write_live("goat_env.py", "TOKEN = 'x'\n")
        m = _manifest(self.tmp, ["goat_env.py"])
        ok, _, _ = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok)
        ok, failures, _ = sync_mod.sync(self.live, self.run, m, check_only=True)
        self.assertTrue(ok, failures)

    def test_check_only_fails_naming_drifted_file(self):
        self.write_live("goat_merge.py", "v = 2\n")
        m = _manifest(self.tmp, ["goat_merge.py"])
        ok, _, _ = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok)
        with open(os.path.join(self.run, "goat_merge.py"), "w") as f:
            f.write("v = 1  # stale live copy\n")
        ok, failures, _ = sync_mod.sync(self.live, self.run, m, check_only=True)
        self.assertFalse(ok)
        self.assertTrue(any("goat_merge.py" in f for f in failures), failures)

    def test_check_only_fails_naming_missing_run_file(self):
        self.write_live("story_validator.py")
        m = _manifest(self.tmp, ["story_validator.py"])
        ok, failures, _ = sync_mod.sync(self.live, self.run, m, check_only=True)
        self.assertFalse(ok)
        self.assertTrue(any("story_validator.py" in f for f in failures), failures)

    def test_real_manifest_loads_and_covers_f263_seven(self):
        names = sync_mod.load_manifest(
            os.path.join(FILES, "gate_modules_manifest.json"))
        for required in ("engine/goat_verifier.py", "verifier_params.json",
                         "xg_fetcher.py", "run_manifest.py", "goat_errors.py",
                         "story_validator.py", "goat_env.py",
                         # board_gate/validate_board/slip_builder import
                         # it; missing here, run folders gated without
                         # story labels (15 Dec 2026 early WITHHELD).
                         "story_gate.py", "board_gate.py",
                         # rss_news.py reads its source list from the
                         # config beside it; missing here, the sync
                         # never carried it and the news route fell
                         # back to two feeds, so ESPN and Sky Sports
                         # never ran (25 Dec 2026 run folder).
                         "rss_news.py", "rss_sources_config.json",
                         # Same class, lane 1880 audit: each config is
                         # read beside its synced module, so missing
                         # here the sync never carries it and a run
                         # folder copy goes stale or missing. That
                         # includes the story kill switch flag.
                         "apwin_aliases.json", "apwin_xg_config.json",
                         "story_params.json", "xg_team_urls.json"):
            self.assertIn(required, names)
        for name in names:
            self.assertTrue(os.path.isfile(os.path.join(FILES, name)),
                            f"manifest lists {name} but it is not in files/")

    def _real_live_dir(self, manifest):
        """Temp live dir holding a copy of the real manifest set.

        Sync refuses a live dir with no release record, and the
        repo files/ tree carries none, so the real-set tests sync
        from a temp dir that copies every manifest name and adds
        the lawful release record fixture from setUp. Copies,
        not symlinks: lane 4434 refuses a source symlink that
        resolves outside the live dir, which is exactly the
        shape a link back into the repo would take.
        """
        live = os.path.join(self.tmp, "real_live")
        os.makedirs(live)
        for name in sync_mod.load_manifest(manifest):
            dst = os.path.join(live, name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(FILES, name), dst)
        shutil.copyfile(os.path.join(self.live, "release_sha.json"),
                        os.path.join(live, "release_sha.json"))
        return live

    def test_real_manifest_sync_carries_rss_config_byte_for_byte(self):
        # Sync the real manifest set from files/ into a fresh folder
        # and prove the rss config arrives identical, so the news
        # route in the run folder sees every enabled source.
        manifest = os.path.join(FILES, "gate_modules_manifest.json")
        ok, failures, copied = sync_mod.sync(
            self._real_live_dir(manifest), self.run, manifest)
        self.assertTrue(ok, failures)
        self.assertIn("rss_sources_config.json", copied)
        with open(os.path.join(FILES, "rss_sources_config.json"),
                  "rb") as a, open(
                      os.path.join(self.run, "rss_sources_config.json"),
                      "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_real_manifest_sync_carries_reader_configs_byte_for_byte(self):
        # Sync the real manifest set from files/ into a fresh folder
        # and prove every config read beside a synced module arrives
        # identical, so no run folder reader sees a stale copy.
        manifest = os.path.join(FILES, "gate_modules_manifest.json")
        ok, failures, copied = sync_mod.sync(
            self._real_live_dir(manifest), self.run, manifest)
        self.assertTrue(ok, failures)
        for name in ("apwin_aliases.json", "apwin_xg_config.json",
                     "story_params.json", "xg_team_urls.json"):
            self.assertIn(name, copied)
            with open(os.path.join(FILES, name), "rb") as a, open(
                    os.path.join(self.run, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)

    # Lane 4417, withheld manifest sync route (lane 4407 Option B).
    # The withheld writers sync only if their entrypoints and the
    # files those entrypoints import are manifest names, and only
    # if the sync keeps the executable bit the wrapper and CLI
    # need. Each test below is red on the pre-slice head.

    def test_withheld_six_names_in_manifest_once_with_placement(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as f:
            data = json.load(f)
        core = data.get("modules", [])
        closure = data.get("import_closure", [])
        for name in ("goat_verify", "run_verifier_agent.sh",
                     "verifier_agent.py"):
            self.assertEqual(core.count(name), 1, name)
            self.assertNotIn(name, closure)
        for name in ("verifier_agent_audit.py", "verifier_fixloop.py",
                     "fix_config.json"):
            self.assertEqual(closure.count(name), 1, name)
            self.assertNotIn(name, core)

    def test_withheld_entrypoint_local_imports_are_manifest_names(self):
        names = set(sync_mod.load_manifest(
            os.path.join(FILES, "gate_modules_manifest.json")))
        for entry in ("goat_verify", "verifier_agent.py"):
            with open(os.path.join(FILES, entry), encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=entry)
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(a.name.split(".")[0]
                                    for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            for mod in sorted(imported):
                # A local import is one whose module file sits beside
                # the entrypoint. Stdlib names have no such file, so
                # this derives the obligation from the code itself
                # and a new local import cannot reopen the omission.
                if os.path.isfile(os.path.join(FILES, mod + ".py")):
                    self.assertIn(mod + ".py", names,
                                  f"{entry} imports {mod} but "
                                  f"{mod}.py is not a manifest name")

    def test_sync_preserves_executable_and_plain_permission_bits(self):
        self.write_live("tool.sh", "#!/bin/sh\ntrue\n")
        os.chmod(os.path.join(self.live, "tool.sh"), 0o755)
        self.write_live("plain.py", "x = 1\n")
        os.chmod(os.path.join(self.live, "plain.py"), 0o644)
        m = _manifest(self.tmp, ["tool.sh", "plain.py"])
        ok, failures, _ = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        for name, want_exec in (("tool.sh", True), ("plain.py", False)):
            with open(os.path.join(self.live, name), "rb") as a, \
                    open(os.path.join(self.run, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)
            got_exec = bool(os.stat(os.path.join(self.run, name)).st_mode
                            & 0o111)
            self.assertEqual(got_exec, want_exec, name)
        # Setuid, setgid and sticky bits never ride the copy:
        # the carried mode is masked to 0o777.
        if os.name != "nt":
            os.chmod(os.path.join(self.live, "tool.sh"), 0o4755)
            ok, failures, _ = sync_mod.sync(self.live, self.run, m)
            self.assertTrue(ok, failures)
            self.assertEqual(
                os.stat(os.path.join(self.run, "tool.sh")).st_mode
                & 0o7777, 0o755)

    def test_sync_carries_withheld_six_byte_for_byte(self):
        six = ["goat_verify", "run_verifier_agent.sh",
               "verifier_agent.py", "verifier_agent_audit.py",
               "verifier_fixloop.py", "fix_config.json"]
        for name in six:
            self.write_live(name, f"bytes of {name}\n")
        os.chmod(os.path.join(self.live, "goat_verify"), 0o755)
        os.chmod(os.path.join(self.live, "run_verifier_agent.sh"), 0o755)
        m = _manifest(self.tmp, six)
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        for name in six:
            self.assertIn(name, copied)
            with open(os.path.join(self.live, name), "rb") as a, \
                    open(os.path.join(self.run, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)
        for name in ("goat_verify", "run_verifier_agent.sh"):
            self.assertTrue(
                os.stat(os.path.join(self.run, name)).st_mode & 0o111,
                name)

    # Lane 4434, manifest traversal and symlink refusal. The
    # manifest stops being trusted input: a name that escapes
    # either folder, by spelling or by symlink, refuses by name
    # before anything is written through it.

    def test_dotdot_manifest_name_refuses_before_any_write(self):
        outside = os.path.join(self.tmp, "outside.py")
        with open(outside, "w", encoding="utf-8") as f:
            f.write("secret = True\n")
        m = _manifest(self.tmp, ["../outside.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertEqual(copied, [])
        self.assertTrue(any("../outside.py" in f for f in failures),
                        failures)
        self.assertEqual(os.listdir(self.run), [])

    def test_absolute_and_backslash_manifest_names_refuse(self):
        for bad in ("/etc/passwd", "engine\\goat_verifier.py",
                    "./a.py", "a//b.py", ""):
            m = _manifest(self.tmp, [bad])
            ok, failures, copied = sync_mod.sync(
                self.live, self.run, m)
            self.assertFalse(ok, bad)
            self.assertEqual(copied, [], bad)
            self.assertTrue(failures, bad)
        self.assertEqual(os.listdir(self.run), [])

    def test_source_symlink_escaping_live_dir_refuses(self):
        outside = os.path.join(self.tmp, "outside.py")
        with open(outside, "w", encoding="utf-8") as f:
            f.write("secret = True\n")
        os.symlink(outside, os.path.join(self.live, "linked.py"))
        m = _manifest(self.tmp, ["linked.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("linked.py", copied)
        self.assertTrue(any("linked.py" in f and "symlink" in f
                            for f in failures), failures)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "linked.py")))

    def test_destination_parent_symlink_refuses(self):
        os.makedirs(os.path.join(self.live, "engine"))
        self.write_live(os.path.join("engine", "mod.py"))
        escape = os.path.join(self.tmp, "escape")
        os.makedirs(escape)
        os.symlink(escape, os.path.join(self.run, "engine"))
        m = _manifest(self.tmp, ["engine/mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("engine/mod.py", copied)
        self.assertTrue(any("engine/mod.py" in f and "symlink" in f
                            for f in failures), failures)
        self.assertEqual(os.listdir(escape), [])

    def test_destination_file_symlink_refuses(self):
        self.write_live("mod.py", "new = True\n")
        victim = os.path.join(self.tmp, "victim.py")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("old = True\n")
        os.symlink(victim, os.path.join(self.run, "mod.py"))
        m = _manifest(self.tmp, ["mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("mod.py", copied)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "old = True\n")

    def test_lawful_nested_name_still_syncs(self):
        os.makedirs(os.path.join(self.live, "engine"))
        self.write_live(os.path.join("engine", "mod.py"), "x = 2\n")
        m = _manifest(self.tmp, ["engine/mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        self.assertIn("engine/mod.py", copied)

    def test_sync_live_manifest_loader_refuses_dotdot(self):
        import sync_live_from_repo as live_mod
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        with open(os.path.join(repo, "gate_modules_manifest.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"modules": ["../outside.py"],
                       "import_closure": []}, f)
        with self.assertRaises(ValueError):
            live_mod._manifest_names(repo)

    def test_duplicate_manifest_names_still_refuse(self):
        self.write_live("a.py")
        m = _manifest(self.tmp, ["a.py", "a.py"])
        ok, failures, _ = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertTrue(any("duplicates" in f for f in failures),
                        failures)





class SyncHardlinkRaceCase(SyncCase):
    """Lane 4467 slice A: hardlink source, swap races, and the
    backup and test-sync destination shapes lane 4458 audited.
    Each test is red on the lane 4434 base."""

    def _outside(self, content="outside = True\n"):
        path = os.path.join(self.tmp, "outside.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_source_hardlink_refuses_by_name(self):
        outside = self._outside()
        os.link(outside, os.path.join(self.live, "mod.py"))
        m = _manifest(self.tmp, ["mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("mod.py", copied)
        self.assertTrue(any("mod.py" in f and "hardlink" in f
                            for f in failures), failures)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "mod.py")))

    def test_source_symlink_swap_after_guard_refuses(self):
        self.write_live("mod.py", "inside = True\n")
        outside = self._outside()
        real_guard = sync_mod.path_failures

        def swapping_guard(names, live_dir, run_dir):
            result = real_guard(names, live_dir, run_dir)
            os.unlink(os.path.join(live_dir, "mod.py"))
            os.symlink(outside, os.path.join(live_dir, "mod.py"))
            return result

        sync_mod.path_failures = swapping_guard
        self.addCleanup(setattr, sync_mod, "path_failures", real_guard)
        m = _manifest(self.tmp, ["mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("mod.py", copied)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "mod.py")))

    def test_destination_parent_swap_after_guard_refuses(self):
        os.makedirs(os.path.join(self.live, "engine"))
        self.write_live(os.path.join("engine", "mod.py"))
        os.makedirs(os.path.join(self.run, "engine"))
        escape = os.path.join(self.tmp, "escape")
        os.makedirs(escape)
        real_guard = sync_mod.path_failures

        def swapping_guard(names, live_dir, run_dir):
            result = real_guard(names, live_dir, run_dir)
            os.rmdir(os.path.join(run_dir, "engine"))
            os.symlink(escape, os.path.join(run_dir, "engine"))
            return result

        sync_mod.path_failures = swapping_guard
        self.addCleanup(setattr, sync_mod, "path_failures", real_guard)
        m = _manifest(self.tmp, ["engine/mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertFalse(ok)
        self.assertNotIn("engine/mod.py", copied)
        self.assertEqual(os.listdir(escape), [])

    def test_destination_hardlink_replaced_outside_untouched(self):
        # The backup copy shape: a hardlink planted at the
        # destination name must be replaced itself, and the
        # outside file it links to must keep its bytes.
        self.write_live("mod.py", "new = True\n")
        victim = self._outside("victim = True\n")
        os.link(victim, os.path.join(self.run, "mod.py"))
        digest = sync_mod.copy_guarded(self.live, "mod.py", self.run)
        self.assertTrue(digest)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim = True\n")
        with open(os.path.join(self.run, "mod.py"),
                  encoding="utf-8") as f:
            self.assertEqual(f.read(), "new = True\n")
        self.assertEqual(
            os.stat(os.path.join(self.run, "mod.py")).st_nlink, 1)

    def test_check_only_destination_hardlink_refuses(self):
        self.write_live("mod.py", "same = True\n")
        m = _manifest(self.tmp, ["mod.py"])
        ok, failures, _ = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        outside = self._outside("same = True\n")
        os.unlink(os.path.join(self.run, "mod.py"))
        os.link(outside, os.path.join(self.run, "mod.py"))
        ok, failures, _ = sync_mod.sync(
            self.live, self.run, m, check_only=True)
        self.assertFalse(ok)
        self.assertTrue(any("mod.py" in f and "hardlink" in f
                            for f in failures), failures)

    def test_sync_tests_destination_hardlink_outside_untouched(self):
        import sync_live_from_repo as live_mod
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "tests"))
        with open(os.path.join(repo, "tests", "test_x.py"), "w",
                  encoding="utf-8") as f:
            f.write("new = True\n")
        os.makedirs(os.path.join(self.live, "tests"))
        victim = self._outside("victim = True\n")
        os.link(victim, os.path.join(self.live, "tests", "test_x.py"))
        copied, _removed = live_mod.sync_tests(repo, self.live)
        self.assertIn("tests/test_x.py", copied)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim = True\n")
        with open(os.path.join(self.live, "tests", "test_x.py"),
                  encoding="utf-8") as f:
            self.assertEqual(f.read(), "new = True\n")

    def test_sync_tests_source_symlink_refuses(self):
        import sync_live_from_repo as live_mod
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "tests"))
        outside = self._outside()
        os.symlink(outside, os.path.join(repo, "tests", "test_x.py"))
        with self.assertRaises(OSError):
            live_mod.sync_tests(repo, self.live)
        self.assertFalse(os.path.exists(
            os.path.join(self.live, "tests", "test_x.py")))

    def test_lawful_link_count_one_nested_still_syncs(self):
        os.makedirs(os.path.join(self.live, "engine"))
        self.write_live(os.path.join("engine", "mod.py"), "x = 3\n")
        self.assertEqual(os.stat(os.path.join(
            self.live, "engine", "mod.py")).st_nlink, 1)
        m = _manifest(self.tmp, ["engine/mod.py"])
        ok, failures, copied = sync_mod.sync(self.live, self.run, m)
        self.assertTrue(ok, failures)
        self.assertIn("engine/mod.py", copied)

if __name__ == "__main__":
    unittest.main()
