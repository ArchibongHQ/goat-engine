"""23 Dec 2026 withheld recurrence: drifted live gate entrypoints were
outside the manifest, no repo-to-live sync step existed in the cron
bodies, and early empty slips carried no named empty reason, so the
early checklist final gate failed slip-build on honest empty slips.
"""
import ast
import glob
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import merge_early  # noqa: E402
import run_checklist  # noqa: E402


class EarlyEmptyReason(unittest.TestCase):
    def test_empty_early_slips_name_the_reason(self):
        slips = [
            merge_early.slip_doc(
                "Overnight", "Overnight", [], qualified=0,
                empty_detail="no senior early selection was eligible"),
            merge_early.slip_doc(
                "NONSENIOR", "NONSENIOR", [], qualified=2,
                empty_detail="clean gate removed every leg"),
        ]
        for slip in slips:
            self.assertTrue(slip["empty_reason"], slip)
        self.assertIn("0 qualified", slips[0]["empty_reason"])
        self.assertIn("2 qualified", slips[1]["empty_reason"])
        status, evidence = run_checklist.empty_slip_check({"slips": slips})
        self.assertNotEqual(status, "FAIL", evidence)
        fails, _warns, _notes = run_checklist.empty_slip_gate(slips)
        self.assertEqual(fails, [])


class EarlyRunDir(unittest.TestCase):
    def test_run_dir_comes_from_env_or_date_folder(self):
        run, date = merge_early.resolve_run_dir(
            {"GOAT_RUN_DIR": "/tmp/daily-runs/2026-12-23"}, "/elsewhere")
        self.assertEqual(run, "/tmp/daily-runs/2026-12-23")
        self.assertEqual(date, "2026-12-23")
        run, date = merge_early.resolve_run_dir(
            {}, "/tmp/daily-runs/2026-12-24")
        self.assertEqual((run, date),
                         ("/tmp/daily-runs/2026-12-24", "2026-12-24"))


class ManifestEntrypoints(unittest.TestCase):
    def test_gate_entrypoints_are_in_manifest(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        for name in ("preflight.py", "sync_run_folder.py",
                     "sync_live_from_repo.py", "merge_early.py",
                     "emit_withheld.py", "gate_modules_manifest.json",
                     "pipeline_health.py",
                     "calibration_freeze.py",
                     "generate_checklist_template.py",
                     "hypothesis_registry.py",
                     "early_integrity_shadow.py",
                     "book_early_slips.py",
                     "closing_sweep_state.py",
                     "backup_to_r2.py", "backup_worker.js",
                     "backup_to_dropbox.py"):
            self.assertIn(name, names)

    def test_stage_chain_and_every_staged_file_are_in_manifest(self):
        # 24 Dec 2026, about 01:02 Nigerian time: Phase A staging
        # failed closed because v2_blend_live.py, v2_verifier.py
        # and v2_front_desk.py sat in the repo and in the staging
        # list, but outside this manifest, so the live sync never
        # carried them and the staging step had no live copy to
        # stage. The three files were copied live by hand as a
        # bridge. The same scan found four more staged files and
        # the staging entrypoint itself outside the manifest, and
        # the live staging entrypoint was stale against the repo.
        # Derive the required set from the staging list in code,
        # not from imports, because a staged support file may
        # have no importer at all and still be required in every
        # run folder. A renamed staged file fails the existence
        # check, and a duplicate manifest entry fails the count
        # check, so neither can reopen the omission quietly.
        with open(os.path.join(FILES, "stage_run_chain.py"),
                  encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        staged = None
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", "")
                    == "STAGE_FILES"):
                staged = [elt.value for elt in node.value.elts]
        self.assertIsNotNone(staged)
        for name in ("v2_blend_live.py", "v2_verifier.py",
                     "v2_front_desk.py"):
            self.assertIn(name, staged)
        self.assertEqual(len(staged), len(set(staged)))
        for name in staged:
            self.assertTrue(
                os.path.isfile(os.path.join(FILES, name)), name)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        listed = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(sorted(set(staged) - set(listed)), [])
        self.assertIn("stage_run_chain.py", manifest["modules"])

    def test_closing_sweep_state_standalone_manifest_copy_runs(self):
        # The closing cron executes closing_sweep_state.py from a
        # folder populated by the manifest sync. Listing the
        # entrypoint alone is not enough: every local module it
        # imports must travel with it, or the standalone copy dies
        # with ModuleNotFoundError before it can record coverage.
        # Derive the closure from the code, copy only the manifest
        # subset of it into a clean folder, and run the real CLI.
        modules = {}
        for filename in os.listdir(FILES):
            if filename.endswith(".py"):
                modules[filename[:-3]] = filename
        seen = set()
        queue = ["closing_sweep_state"]
        while queue:
            current = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            with open(os.path.join(FILES, modules[current]),
                      encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                imported = []
                if isinstance(node, ast.Import):
                    imported = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported = [node.module]
                for name in imported:
                    root = name.split(".")[0]
                    if root in modules and root not in seen:
                        queue.append(root)
        required = {modules[name] for name in seen}
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertEqual(sorted(required - names), [])
        with tempfile.TemporaryDirectory() as root:
            standalone = os.path.join(root, "standalone")
            os.makedirs(standalone)
            for name in sorted(required & names):
                shutil.copyfile(os.path.join(FILES, name),
                                os.path.join(standalone, name))
            fixtures = os.path.join(root, "fixtures.json")
            captured = os.path.join(root, "captured.json")
            with open(fixtures, "w", encoding="utf-8") as fh:
                json.dump([{"fixture_id": "early",
                            "kickoff": "2026-12-23T02:00:00+01:00"}], fh)
            with open(captured, "w", encoding="utf-8") as fh:
                json.dump({"early": 1.90}, fh)
            out = subprocess.run(
                [sys.executable,
                 os.path.join(standalone, "closing_sweep_state.py"),
                 "--fixtures", fixtures, "--captured", captured,
                 "--state", os.path.join(root, "state.json"),
                 "--now", "2026-12-23T08:50:00+01:00"],
                capture_output=True, text=True, cwd=root)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("ModuleNotFoundError", out.stderr)

    def test_arbiter_producer_full_module_set_is_in_manifest(self):
        # The producer is a board entrypoint. If any module it can
        # import, directly or through a sibling, sits outside the
        # manifest, live sync and run folder sync can leave that
        # module stale or missing while the producer itself moves.
        # Derive the set from the code so a new import cannot
        # quietly reopen the omission.
        modules = {}
        for base, dirs, filenames in os.walk(FILES):
            dirs[:] = [d for d in dirs
                       if d not in ("tests", "tmp", "__pycache__",
                                    "oracle_imported", "golden_master")]
            for filename in filenames:
                if not filename.endswith(".py"):
                    continue
                rel = os.path.relpath(os.path.join(base, filename), FILES)
                name = rel[:-3].replace(os.sep, ".")
                if name.endswith(".__init__"):
                    name = name[:-9]
                modules[name] = rel
        seen = set()
        queue = ["arbiter_producer"]
        while queue:
            current = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            with open(os.path.join(FILES, modules[current]),
                      encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            imported = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.append(node.module)
            for name in imported:
                parts = name.split(".")
                for end in range(len(parts), 0, -1):
                    candidate = ".".join(parts[:end])
                    if candidate in modules:
                        if candidate not in seen:
                            queue.append(candidate)
                        break
        required = {modules[name] for name in seen}
        required.update(("arbiter_config.json", "trinity_config.json",
                         "oracle_imported/MANIFEST.json"))
        with open(os.path.join(FILES, "oracle_imported", "MANIFEST.json"),
                  encoding="utf-8") as fh:
            oracle_files = json.load(fh)["files"]
        required.update("oracle_imported/" + name for name in oracle_files)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertEqual(sorted(required - names), [])


    def test_entrypoint_import_closures_are_in_manifest(self):
        # run_manifest, run_checklist, send_telegram,
        # morning_scoring, build_report and both bookers are
        # manifest entrypoints, but an entrypoint
        # alone does not travel safely. Every local module it can
        # import, directly or through a sibling, must be in the
        # manifest or live sync can leave that module stale or
        # missing while the entrypoint itself moves. Derive the set
        # from the code so a new import cannot reopen the omission.
        modules = {}
        for base, dirs, filenames in os.walk(FILES):
            dirs[:] = [d for d in dirs
                       if d not in ("tests", "tmp", "__pycache__",
                                    "oracle_imported", "golden_master")]
            for filename in filenames:
                if not filename.endswith(".py"):
                    continue
                rel = os.path.relpath(os.path.join(base, filename), FILES)
                name = rel[:-3].replace(os.sep, ".")
                if name.endswith(".__init__"):
                    name = name[:-9]
                modules[name] = rel
        seen = set()
        queue = ["run_manifest", "run_checklist", "send_telegram",
                 "morning_scoring", "build_report",
                 "book_slips_api", "book_main_slips"]
        while queue:
            current = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            with open(os.path.join(FILES, modules[current]),
                      encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            imported = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.append(node.module)
            for name in imported:
                parts = name.split(".")
                for end in range(len(parts), 0, -1):
                    candidate = ".".join(parts[:end])
                    if candidate in modules:
                        if candidate not in seen:
                            queue.append(candidate)
                        break
        required = {modules[name] for name in seen}
        required.update(("run_checklist.json", "slips_config.json"))
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertEqual(sorted(required - names), [])



class CanonicalExecutingTree(unittest.TestCase):
    """24 Dec 2026 suite tree divergence: the green repo suite proved
    the 290 file manifest, while acquire, merge, enrichment, the
    story selector and the odds refresh that built the board were
    older live copies outside the manifest. The executed set is
    derived here from the manifest modules, the staging list, the
    board cron bodies and the analysis entrypoints, following local
    imports and named .py strings, so a newly executed file fails
    this test until the manifest carries it. A renamed file fails
    the existence check on its manifest entry. A generated run
    folder output is never an entrypoint, so it is never required.
    """

    ANALYSIS = ("acquire.py", "merge_main.py", "enrich_v2.py",
                "story_selector.py", "refresh_selection_odds.py",
                "stage_run_chain.py")

    def test_every_executed_pipeline_file_is_in_manifest(self):
        top = {name for name in os.listdir(FILES)
               if name.endswith(".py")
               and os.path.isfile(os.path.join(FILES, name))}
        by_module = {name[:-3]: name for name in top}
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        listed = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(len(listed), len(set(listed)),
                         "duplicate manifest entry")
        for name in listed:
            self.assertTrue(os.path.isfile(os.path.join(FILES, name)),
                            "manifest entry missing from repo: " + name)
        for name in self.ANALYSIS:
            self.assertIn(name, manifest["modules"])
        with open(os.path.join(FILES, "stage_run_chain.py"),
                  encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        staged = set()
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", "")
                    == "STAGE_FILES"):
                staged = {elt.value for elt in node.value.elts}
        cron_named = set()
        # Board, withheld watcher, health, scoring and Feeling
        # Lucky bodies all execute files the manifest must carry.
        # The banned batch builders are never imported and never
        # staged as ordinary modules, so they stay out by name.
        banned = {"analyse_batch4.py", "analyze_batch6.py"}
        for pattern in ("daily-oracle-pipeline*",
                        "daily-oracle-early-pass*",
                        "daily-oracle-prep*",
                        "daily-oracle-midday-refresh*",
                        "daily-oracle-morning-scoring*",
                        "goat-withheld-watcher-*",
                        "goat-pipeline-health-check*",
                        "goat-feeling-lucky__daily*"):
            for path in glob.glob(os.path.join(
                    REPO, "crons", "daily", pattern)):
                with open(path, encoding="utf-8") as fh:
                    cron_named.update(
                        name for name in re.findall(
                            r"([A-Za-z0-9_]+\.py)", fh.read())
                        if name in top and name not in banned)
        entry = {name for name in
                 set(listed) | staged | cron_named | set(self.ANALYSIS)
                 if name in top}

        def local_refs(name):
            with open(os.path.join(FILES, name),
                      encoding="utf-8", errors="replace") as fh:
                try:
                    parsed = ast.parse(fh.read())
                except SyntaxError:
                    return set()
            found = set()
            for node in ast.walk(parsed):
                if isinstance(node, ast.Import):
                    found.update(alias.name.split(".")[0]
                                 for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    found.add(node.module.split(".")[0])
                elif (isinstance(node, ast.Constant)
                        and isinstance(node.value, str)
                        and re.fullmatch(r"[A-Za-z0-9_./-]+\.py",
                                         node.value)):
                    found.add(os.path.basename(node.value)[:-3])
            return {by_module[mod] for mod in found
                    if mod in by_module
                    and by_module[mod] not in
                    ("analyse_batch4.py", "analyze_batch6.py")}

        executed = set(entry)
        queue = list(entry)
        while queue:
            for nxt in local_refs(queue.pop()):
                if nxt not in executed:
                    executed.add(nxt)
                    queue.append(nxt)
        self.assertEqual(sorted(executed - set(listed)), [])

    def test_acquire_work_comes_from_run_dir_not_hand_edited_date(self):
        # The 24 Dec run folder copy was the stale live acquire with
        # the fixed date edited by hand. The canonical file derives
        # its folder from GOAT_RUN_DIR, then from the dated folder
        # it was staged into.
        for name in ("acquire.py", "early_acquire_stats.py"):
            with open(os.path.join(FILES, name), encoding="utf-8") as fh:
                source = fh.read()
            self.assertIn('os.environ.get("GOAT_RUN_DIR")', source, name)
            self.assertNotIn(
                'WORK = "/home/hatch/workspace/daily-runs/', source, name)

class SyncLiveFromRepo(unittest.TestCase):
    def test_sync_backs_up_drift_then_records_release(self):
        import sync_live_from_repo as sync_live

        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "repo", "files")
            live = os.path.join(td, "live")
            os.makedirs(repo)
            os.makedirs(live)
            manifest = {"modules": ["gate.py"], "import_closure": []}
            with open(os.path.join(repo, "gate_modules_manifest.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(manifest, fh)
            with open(os.path.join(repo, "gate.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("VALUE = 'repo'\n")
            with open(os.path.join(live, "gate.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("VALUE = 'live only'\n")
            with open(os.path.join(live, "keep.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("live only file stays\n")

            ok, failures, report = sync_live.sync_live(
                repo, live, check_repo_state=False)
            self.assertTrue(ok, failures)
            with open(os.path.join(live, "gate.py"),
                      encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "VALUE = 'repo'\n")
            self.assertTrue(os.path.isfile(os.path.join(live, "keep.txt")))
            backup = os.path.join(report["backup_dir"], "gate.py")
            with open(backup, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "VALUE = 'live only'\n")
            with open(os.path.join(live, "release_sha.json"),
                      encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertTrue(record["manifest_digest"])


class CronWiring(unittest.TestCase):
    def test_live_sync_precedes_run_sync_and_preflight(self):
        for name in ("daily-oracle-early-pass__daily@22:00:00.md",
                     "daily-oracle-pipeline__daily@01:00:00.md"):
            with self.subTest(cron=name):
                with open(os.path.join(REPO, "crons", "daily", name),
                          encoding="utf-8") as fh:
                    text = fh.read()
                self.assertLess(text.index("sync_live_from_repo.py"),
                                text.index("sync_run_folder.py"))
                self.assertLess(text.index("sync_run_folder.py"),
                                text.index("GOAT_SHA_GATE=refuse"))


if __name__ == "__main__":
    unittest.main()
