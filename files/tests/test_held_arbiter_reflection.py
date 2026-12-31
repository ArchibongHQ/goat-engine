"""Lane616 commit 1 probes P1.1 to P1.8 for the held Arbiter wrapper.

Every probe asserts refusal before held writes, canonical hashes unchanged,
codes zero, and the named field or path in the fault.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import held_arbiter_reflection as held

REPO = Path(__file__).resolve().parents[2]
GENERATION = "2026-12-25-main-134957-470e9ec4"
GEN_RECORD = "board_generation.json"


def _outside_repo_temporary_directory():
    """Fixture temp outside the repository, whatever TMPDIR says.

    The suite points TMPDIR at files/tests/tmp inside the repo
    (lane728 root cause three). A fixture folder there makes the
    lawful binding test land held_input inside the repo path, and
    the wrapper correctly refuses path_overlap. The refusal is
    right; the fixture placement is the defect. Prefer the system
    temp folder, fall back to a sibling of the repo checkout.
    """
    for base in (Path("/tmp"), REPO.parent):
        try:
            resolved = base.resolve()
        except OSError:
            continue
        if resolved.is_dir() and resolved != REPO \
                and REPO not in resolved.parents:
            return tempfile.TemporaryDirectory(dir=str(resolved))
    raise RuntimeError("no repo-external temp base available")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class HeldFixture(unittest.TestCase):
    def setUp(self):
        try:
            self._cwd_before = os.getcwd()
        except OSError:
            self._cwd_before = str(REPO)
        self.tmp = _outside_repo_temporary_directory()
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        self.held_input = root / "held_input"
        self.held_output = root / "held_output"
        self.canonical = root / "canonical"
        for folder in (self.repo, self.held_input, self.held_output,
                       self.canonical):
            folder.mkdir()
        (self.canonical / "keep.json").write_bytes(b'{"keep": true}\n')
        self.canonical_before = held._hash_tree(self.canonical)
        self.expected = {}
        for name in held.BOUND_INPUTS:
            data = json.dumps({"name": name}).encode()
            (self.held_input / name).write_bytes(data)
            self.expected[name] = {"bytes": len(data), "sha256": _sha(data)}
        self.write_generation()
        self.addCleanup(self.tmp.cleanup)
        # Cleanup order matters (lane728 root cause one): cleanups
        # run last-added first, so the cwd restore registered after
        # the temp cleanup runs before the temp folder is deleted.
        # A test that chdirs into the fixture can then never leave
        # the worker standing in a deleted directory.
        self.addCleanup(self._restore_cwd)

    def _restore_cwd(self):
        try:
            os.chdir(self._cwd_before)
        except OSError:
            os.chdir(REPO)

    def write_generation(self, hashes=None, generation=GENERATION):
        record = {
            "generation": generation,
            "board_date": "2026-12-25",
            "board_time": "13:49:57",
            "hashes": hashes or {
                name: self.expected[name]["sha256"]
                for name in ("verdicts.json", "fixtures.json", "events.json",
                             "enrichment_v2.json")
            },
        }
        data = json.dumps(record, sort_keys=True).encode()
        (self.held_input / GEN_RECORD).write_bytes(data)
        self.expected[GEN_RECORD] = {"bytes": len(data), "sha256": _sha(data)}
        return record

    def assert_refusal(self, code, fn, *args, **kwargs):
        with self.assertRaises(held.HeldRefusal) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(held._hash_tree(self.canonical),
                         self.canonical_before)
        self.assertEqual(list(self.held_output.iterdir()), [])
        return caught.exception

    def paths(self):
        return held._resolve_contained_paths(
            self.repo, self.held_input, self.held_output, self.canonical)


class TestHeldContainment(HeldFixture):
    def test_held_realpath_parent_child_overlap_refuses(self):
        child = self.held_input / "nested"
        child.mkdir()
        fault = self.assert_refusal(
            "path_overlap", held._resolve_contained_paths,
            self.repo, self.held_input, child, self.canonical)
        self.assertIn("held_output", fault.field)
        self.assert_refusal(
            "path_overlap", held._resolve_contained_paths,
            self.repo, self.held_input, self.held_output, child)
        self.assert_refusal(
            "path_overlap", held._resolve_contained_paths,
            self.canonical, self.held_input, self.held_output, self.canonical)

    def test_held_fixture_temp_outside_repo_under_suite_tmpdir(self):
        # Lane728 root cause three regression: suite TMPDIR inside
        # the repo must not pull the fixture inside the repo, and
        # a held_input genuinely inside the repo still refuses.
        suite_tmp = REPO / "files" / "tests" / "tmp"
        with mock.patch.dict(os.environ, {"TMPDIR": str(suite_tmp)}):
            with _outside_repo_temporary_directory() as root:
                self.assertNotIn(REPO, Path(root).resolve().parents)
        self.assertNotIn(REPO, Path(self.tmp.name).resolve().parents)
        fault = self.assert_refusal(
            "path_overlap", held._resolve_contained_paths,
            REPO, REPO / "files", self.held_output, self.canonical)
        self.assertIn("held_input", fault.field)

    def test_held_symlink_escape_refuses(self):
        link = Path(self.tmp.name) / "input_link"
        link.symlink_to(self.held_input, target_is_directory=True)
        fault = self.assert_refusal(
            "symlink_escape", held._resolve_contained_paths,
            self.repo, link, self.held_output, self.canonical)
        self.assertEqual(fault.field, "held_input")
        inner = self.held_input / "extra_link.json"
        inner.symlink_to(self.canonical / "keep.json")
        self.assert_refusal(
            "symlink_input", held._inventory_exact_inputs,
            self.held_input, self.expected, GEN_RECORD)

    def test_held_extra_input_file_refuses_by_name(self):
        (self.held_input / "paired.jsonl").write_bytes(b"{}\n")
        fault = self.assert_refusal(
            "extra_input", held._inventory_exact_inputs,
            self.held_input, self.expected, GEN_RECORD)
        self.assertIn("paired.jsonl", fault.field)
        (self.held_input / "paired.jsonl").unlink()
        (self.held_input / "events.json").unlink()
        fault = self.assert_refusal(
            "missing_input", held._inventory_exact_inputs,
            self.held_input, self.expected, GEN_RECORD)
        self.assertIn("events.json", fault.field)

    def test_held_missing_generation_record_refuses(self):
        (self.held_input / GEN_RECORD).unlink()
        fault = self.assert_refusal(
            "missing_generation_record", held._load_generation_proof,
            self.held_input / GEN_RECORD, GENERATION, self.expected)
        self.assertIn(GEN_RECORD, fault.field)
        expected = dict(self.expected)
        del expected[GEN_RECORD]
        self.assert_refusal(
            "missing_generation_record", held._inventory_exact_inputs,
            self.held_input, expected, GEN_RECORD)

    def test_held_generation_hash_mismatch_refuses(self):
        hashes = {name: self.expected[name]["sha256"] for name in
                  ("verdicts.json", "fixtures.json", "events.json",
                   "enrichment_v2.json")}
        hashes["verdicts.json"] = "0" * 64
        self.write_generation(hashes=hashes)
        fault = self.assert_refusal(
            "generation_hash_mismatch", held._load_generation_proof,
            self.held_input / GEN_RECORD, GENERATION, self.expected)
        self.assertIn("verdicts.json", fault.field)
        self.write_generation(generation="another-generation")
        self.assert_refusal(
            "generation_mismatch", held._load_generation_proof,
            self.held_input / GEN_RECORD, GENERATION, self.expected)


class TestHeldEnvironment(HeldFixture):
    def test_held_ambient_environment_is_pinned_before_import(self):
        captured = {}

        def fake_execve(path, argv, env):
            captured.update(path=path, argv=argv, env=env)
            raise RuntimeError("exec captured")

        scratch = self.held_output / "scratch"
        scratch.mkdir()
        cwd_before = os.getcwd()
        with mock.patch.dict(os.environ,
                             {"GOAT_RUN_DIR": "/tmp/ambient",
                              "SECRET_SHAPED": "never-carried"}, clear=False):
            os.environ.pop(held.PINNED_MARKER, None)
            with mock.patch.object(held.os, "execve", fake_execve):
                with self.assertRaises(RuntimeError):
                    held._pinned_reexec(
                        ["--held-input", str(self.held_input)],
                        REPO / "files", scratch)
        self.assertEqual(os.getcwd(), cwd_before)
        env = captured["env"]
        self.assertEqual(env["TZ"], "Africa/Lagos")
        self.assertEqual(env["PYTHONHASHSEED"], "0")
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(env["PYTHONPATH"], str(REPO / "files"))
        self.assertNotIn("GOAT_RUN_DIR", env)
        self.assertNotIn("SECRET_SHAPED", env)
        self.assertIn("-B", captured["argv"])
        self.assertIn("-S", captured["argv"])
        with mock.patch.dict(os.environ, {held.PINNED_MARKER: "1"}):
            self.assertFalse(held._pinned_reexec([], REPO / "files", scratch))
        source = Path(held.__file__).read_text()
        for forbidden in ("import slip_builder", "import arbiter_producer",
                          "import book_", "import delivery"):
            self.assertNotIn(forbidden, source)

    def test_held_failed_exec_restores_cwd_poisoner_then_victim(self):
        # Lane728 root cause one regression, same process order as
        # the reshared suite worker: the poisoner runs first, its
        # scratch is deleted by cleanup, then a victim that calls
        # os.getcwd() must still work.
        import shutil

        import slip_builder
        cwd_before = os.getcwd()
        scratch = self.held_output / "scratch"
        scratch.mkdir()

        def fake_execve(path, argv, env):
            raise RuntimeError("exec captured")

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(held.PINNED_MARKER, None)
            os.environ.pop("GOAT_RUN_DIR", None)
            with mock.patch.object(held.os, "execve", fake_execve):
                with self.assertRaises(RuntimeError):
                    held._pinned_reexec([], REPO / "files", scratch)
            self.assertEqual(os.getcwd(), cwd_before)
            shutil.rmtree(scratch)
            self.assertEqual(os.getcwd(), cwd_before)
            # Victim: pre-existing slip builder helper whose first
            # act is os.getcwd() for the early Overnight legs. The
            # defect was FileNotFoundError from getcwd, so any
            # lawful return (None or carried legs) passes.
            result = slip_builder._early_overnight_legs([])
            self.assertIsInstance(result, (type(None), list))


class TestHeldBinding(HeldFixture):
    def make_git_repo(self):
        repo = self.repo
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "tracked.txt").write_text("one\n")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "-C", str(repo), "add", "tracked.txt"],
                       check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "one"],
                       check=True, env=env)
        head = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        tree = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD^{tree}"],
            text=True).strip()
        return head, tree

    def test_held_dirty_checkout_refuses(self):
        head, tree = self.make_git_repo()
        (self.repo / "tracked.txt").write_text("two\n")
        fault = self.assert_refusal(
            "dirty_checkout", held._bind_checkout_and_modules,
            self.repo, head, tree)
        self.assertIn("tracked.txt", fault.field)
        self.assert_refusal(
            "head_mismatch", held._bind_checkout_and_modules,
            self.repo, "0" * 40, tree)

    def _bind_in_subprocess(self, head, tree, mode):
        # Lane728 root cause two: judge the bind in a fresh
        # subprocess whose import surface matches a real pinned
        # run (Python path is repository files only), never in
        # this host worker. A host worker may already carry an
        # outside-files fixture module loaded by another test file,
        # and judging host modules made this test fail under suite
        # resharing. The production refusal is unchanged: the rogue
        # mode still proves an outside module refuses by name inside
        # the isolated process.
        script = (
            "import json, sys, types\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import held_arbiter_reflection as held\n"
            "repo, head, tree, mode, rogue_dir = sys.argv[2:7]\n"
            "try:\n"
            "    if mode == 'rogue':\n"
            "        rogue = types.ModuleType('rogue_held_module')\n"
            "        rogue.__file__ = rogue_dir + '/rogue.py'\n"
            "        sys.modules['rogue_held_module'] = rogue\n"
            "        held._bind_checkout_and_modules(repo, head, tree)\n"
            "    elif mode == 'drift':\n"
            "        binding = held._bind_checkout_and_modules(\n"
            "            repo, head, tree)\n"
            "        drifted = dict(binding['modules'])\n"
            "        drifted['held_arbiter_reflection'] = '0' * 64\n"
            "        held._bind_checkout_and_modules(\n"
            "            repo, head, tree, drifted)\n"
            "    else:\n"
            "        binding = held._bind_checkout_and_modules(\n"
            "            repo, head, tree)\n"
            "        print(json.dumps({'ok': True,\n"
            "                          'modules': binding['modules']}))\n"
            "        sys.exit(0)\n"
            "    print(json.dumps({'ok': True, 'modules': {}}))\n"
            "except held.HeldRefusal as fault:\n"
            "    print(json.dumps({'ok': False, 'code': fault.code,\n"
            "                      'field': fault.field}))\n"
        )
        env = {name: value for name, value in os.environ.items()
               if name != held.PINNED_MARKER}
        env["PYTHONPATH"] = str(REPO / "files")
        done = subprocess.run(
            [sys.executable, "-B", "-S", "-c", script,
             str(REPO / "files"), str(REPO), head, tree, mode,
             str(self.canonical)],
            capture_output=True, text=True, timeout=180, env=env,
            cwd=self.tmp.name)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_held_transitive_module_drift_refuses(self):
        # Simulate the reshared suite worker: another test file has
        # already loaded a fixture module that sits outside files,
        # into this host process. The fixture module is made here in
        # a temporary directory rather than borrowed from scripts/,
        # so the test does not depend on a real repository module.
        fixture_dir = Path(self.tmp.name) / "reshared_modules"
        fixture_dir.mkdir()
        fixture_path = fixture_dir / "rejected_grep.py"
        fixture_path.write_text("FIXTURE = True\n", encoding="utf-8")
        spec = importlib.util.spec_from_file_location(
            "rejected_grep", fixture_path)
        module = importlib.util.module_from_spec(spec)
        path_before = list(sys.path)
        absent = object()
        module_before = sys.modules.get("rejected_grep", absent)
        sys.path.insert(0, str(fixture_dir))
        sys.modules["rejected_grep"] = module
        try:
            spec.loader.exec_module(module)
            self.assertIn("rejected_grep", sys.modules)
            head = subprocess.check_output(
                ["git", "-C", str(REPO), "rev-parse", "HEAD"],
                text=True).strip()
            tree = subprocess.check_output(
                ["git", "-C", str(REPO), "rev-parse", "HEAD^{tree}"],
                text=True).strip()
            plain = self._bind_in_subprocess(head, tree, "plain")
            self.assertTrue(plain["ok"], plain)
            self.assertIn("held_arbiter_reflection", plain["modules"])
            self.assertNotIn("rejected_grep", plain["modules"])
            drift = self._bind_in_subprocess(head, tree, "drift")
            self.assertFalse(drift["ok"], drift)
            self.assertEqual(drift["code"], "module_drift")
            self.assertIn("held_arbiter_reflection", drift["field"])
            rogue = self._bind_in_subprocess(head, tree, "rogue")
            self.assertFalse(rogue["ok"], rogue)
            self.assertEqual(rogue["code"], "module_outside_repository")
            self.assertIn("rogue_held_module", rogue["field"])
            self.assertEqual(held._hash_tree(self.canonical),
                             self.canonical_before)
            self.assertEqual(list(self.held_output.iterdir()), [])
        finally:
            # Restore the prior sys.modules registration, or remove
            # the fixture if there was none, and restore sys.path,
            # so the test leaks neither into later tests in this
            # worker and destroys no module another test loaded.
            if module_before is absent:
                sys.modules.pop("rejected_grep", None)
            else:
                sys.modules["rejected_grep"] = module_before
            sys.path[:] = path_before
        if module_before is absent:
            self.assertNotIn("rejected_grep", sys.modules)
        else:
            self.assertIs(sys.modules["rejected_grep"], module_before)
        self.assertEqual(sys.path, path_before)

    def test_held_lawful_binding_prints_codes_zero(self):
        inventory = held._inventory_exact_inputs(
            self.held_input, self.expected, GEN_RECORD)
        proof = held._load_generation_proof(
            self.held_input / GEN_RECORD, GENERATION, inventory)
        self.assertEqual(proof["generation"], GENERATION)
        head = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
        tree = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD^{tree}"],
            text=True).strip()
        inventory_path = Path(self.tmp.name) / "expected.json"
        inventory_path.write_text(json.dumps(self.expected))
        # Lane695 fix for lane679 medium finding: run the lawful
        # binding in a fresh subprocess through the real pinned
        # re-exec, never in this host process. Other test files
        # preload forbidden roots such as arbiter_booking into
        # sys.modules, and judging host modules made this test
        # order dependent. The real held boundary is unchanged:
        # the subprocess starts clean, re-execs pinned, and its
        # own import boundary is what gets recorded.
        env = {name: value for name, value in os.environ.items()
               if name != held.PINNED_MARKER}
        done = subprocess.run(
            [sys.executable,
             str(REPO / "files" / "held_arbiter_reflection.py"),
             "--repo", str(REPO),
             "--held-input", str(self.held_input),
             "--held-output", str(self.held_output),
             "--canonical", str(self.canonical),
             "--expected-head", head,
             "--expected-tree", tree,
             "--expected-generation", GENERATION,
             "--generation-record", GEN_RECORD,
             "--expected-inventory", str(inventory_path)],
            capture_output=True, text=True, timeout=180, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result["codes"], [])
        self.assertEqual(result["code_count"], 0)
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(result["held"])
        self.assertEqual(held._hash_tree(self.canonical),
                         self.canonical_before)


def lawful_census():
    return {
        "universe": ["e1", "e2", "e3", "e4", "e5", "e6"],
        "considered": ["e1", "e2", "e3", "e4", "e5"],
        "choices": ["e1", "e2", "e3", "e4"],
        "applied_verdicts": ["e1", "e2", "e3", "e4"],
        "signed_coverage": ["e1", "e2", "e3", "e4"],
        "exact_coverage": ["e1", "e2", "e3"],
        "category_legs": {
            "3 odds": ["e1", "e2"],
            "Lottery": ["e1", "e2", "e3", "e4"],
        },
        "category_leg_totals": {"3 odds": 2, "Lottery": 4},
    }


class TestHeldAssertions(HeldFixture):
    def test_held_canonical_change_after_writes_faults(self):
        before = held._hash_tree(self.canonical)
        held._assert_canonical_unchanged(
            before, held._hash_tree(self.canonical), "after held writes")
        (self.canonical / "keep.json").write_bytes(b'{"keep": false}\n')
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_canonical_unchanged(
                before, held._hash_tree(self.canonical), "after held writes")
        self.assertEqual(caught.exception.code, "canonical_changed")
        self.assertIn("keep.json", caught.exception.field)
        binding_path = self.held_output / "binding.json"
        with self.assertRaises(held.HeldRefusal):
            held._write_binding_two_stage(
                binding_path, {"generation": GENERATION},
                self.canonical, before, self.held_output)
        self.assertFalse(binding_path.exists())

    def test_held_arithmetic_partition_break_names_event(self):
        summary = held._assert_arithmetic_partitions(lawful_census())
        self.assertEqual(summary["fixture_coverage"], "4 of 4")
        self.assertEqual(summary["exact_coverage"], "3 of 4")
        self.assertEqual(summary["exact_uncovered"], ["e4"])
        broken = lawful_census()
        broken["exact_coverage"] = ["e1", "e2", "e3", "e9"]
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_arithmetic_partitions(broken)
        self.assertEqual(caught.exception.code,
                         "arithmetic_partition_break")
        self.assertIn("e9", caught.exception.field)
        duplicate = lawful_census()
        duplicate["choices"] = ["e1", "e1", "e2", "e3", "e4"]
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_arithmetic_partitions(duplicate)
        self.assertIn("e1", caught.exception.field)
        totals = lawful_census()
        totals["category_leg_totals"] = {"3 odds": 2, "Lottery": 3}
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_arithmetic_partitions(totals)
        self.assertIn("Lottery", caught.exception.field)

    def test_held_named_identity_label_break_faults(self):
        rows = [
            {"name": "Manama Club", "event_id": "e1",
             "role": "signed_final", "labels": ["NOT_SUPPORTED"]},
            {"name": "USM Blida", "event_id": "e2",
             "role": "signed_final", "labels": ["NOT_SUPPORTED"]},
            {"name": "Baish", "event_id": "e3",
             "role": "signed_final", "labels": ["exact_final"]},
            {"name": "Buffer Row", "event_id": "e5",
             "role": "buffer", "labels": ["inside_30_minute_buffer"]},
            {"name": "Producer Skip", "event_id": "e6",
             "role": "producer_skip", "labels": ["no_markets"]},
        ]
        expected = [dict(row, label=row["labels"][0]) for row in rows]
        for row in expected:
            del row["labels"]
        held._assert_named_identities(rows, expected)
        broken = [dict(row) for row in rows]
        broken[2]["labels"] = ["synthetic_only"]
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_named_identities(broken, expected)
        self.assertEqual(caught.exception.code,
                         "named_identity_label_break")
        self.assertIn("Baish", caught.exception.field)
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_named_identities(rows[:-1], expected)
        self.assertIn("Producer Skip", caught.exception.field)
        unlabelled = rows + [{"name": "Extra Final", "event_id": "e4",
                              "role": "signed_final", "labels": []}]
        with self.assertRaises(held.HeldRefusal) as caught:
            held._assert_named_identities(unlabelled, expected)
        self.assertIn("Extra Final", caught.exception.field)

    def test_held_slips_document_leg_mismatch_faults(self):
        document = {"categories": {
            "3 odds": {
                "legs": [
                    {"event_id": "e1", "market": "Over 1.5",
                     "specifier": "1.5", "outcome": "Over", "odds": 1.5},
                    {"event_id": "e2", "market": "Over 1.5",
                     "specifier": "1.5", "outcome": "Over", "odds": 2.0},
                ],
                "combined_odds": 3.0,
            },
            "Lottery": {"legs": [], "combined_odds": None},
        }}
        summary = held._cross_check_slips_document(
            document, ["3 odds", "Lottery"])
        self.assertEqual(summary["3 odds"]["legs"], 2)
        self.assertEqual(summary["3 odds"]["combined_odds"], 3.0)
        wrong = json.loads(json.dumps(document))
        wrong["categories"]["3 odds"]["combined_odds"] = 3.5
        with self.assertRaises(held.HeldRefusal) as caught:
            held._cross_check_slips_document(wrong, ["3 odds", "Lottery"])
        self.assertEqual(caught.exception.code, "slips_document_mismatch")
        self.assertIn("3 odds", caught.exception.field)
        extra = json.loads(json.dumps(document))
        extra["categories"]["Invented"] = {"legs": [],
                                           "combined_odds": None}
        with self.assertRaises(held.HeldRefusal) as caught:
            held._cross_check_slips_document(extra, ["3 odds", "Lottery"])
        self.assertIn("Invented", caught.exception.field)
        duplicate = json.loads(json.dumps(document))
        duplicate["categories"]["3 odds"]["legs"].append(
            dict(duplicate["categories"]["3 odds"]["legs"][0]))
        duplicate["categories"]["3 odds"]["combined_odds"] = 4.5
        with self.assertRaises(held.HeldRefusal) as caught:
            held._cross_check_slips_document(
                duplicate, ["3 odds", "Lottery"])
        self.assertIn("e1", caught.exception.field)

    def test_held_nested_code_value_faults(self):
        held._scan_nested_codes(
            {"held": True, "codes": [], "code_count": 0,
             "booking_allowed": False, "generation": GENERATION})
        cases = [
            ({"outer": [{"note": "ABC12345"}]}, "outer[0].note"),
            ({"codes": ["anything"]}, "codes"),
            ({"deep": {"share_code": "anything"}}, "deep.share_code"),
            ({"booking_allowed": True}, "booking_allowed"),
            ({"link": "https://example.invalid/?code=anything"}, "link"),
        ]
        for payload, path in cases:
            with self.assertRaises(held.HeldRefusal) as caught:
                held._scan_nested_codes(payload)
            self.assertEqual(caught.exception.code, "nested_code")
            self.assertEqual(caught.exception.field, path)
            self.assertNotIn("ABC12345", caught.exception.field)
            self.assertNotIn("anything", caught.exception.field)

    def test_held_binding_hash_recomputes_outside_itself(self):
        before = held._hash_tree(self.canonical)
        binding = {
            "generation": {"generation": GENERATION,
                           "board_time": "13:49:57"},
            "binding": {"head": "a" * 40, "tree": "b" * 40,
                        "wrapper_sha256": "c" * 64,
                        "modules": {"held_arbiter_reflection": "d" * 64}},
            "inputs": self.expected,
            "arithmetic": held._assert_arithmetic_partitions(
                lawful_census()),
            "exact_uncovered_reasons": {"e4": "no lawful home recorded"},
            "verifier_failures": [],
            "verifier_warnings": ["one named warning"],
            "faults": [],
            "limits": ["held proof only, Issue 2 open"],
        }
        path = self.held_output / "binding.json"
        written = held._write_binding_two_stage(
            path, binding, self.canonical, before, self.held_output)
        self.assertEqual(written["codes"], [])
        self.assertEqual(written["code_count"], 0)
        self.assertFalse(written["booking_allowed"])
        self.assertTrue(written["withheld"])
        self.assertEqual(written["held_output_inventory"], {})
        stored = json.loads(path.read_bytes())
        digest = stored.pop("binding_sha256")
        recomputed = _sha(json.dumps(
            stored, sort_keys=True, separators=(",", ":")).encode())
        self.assertEqual(digest, recomputed)
        self.assertEqual(held._hash_tree(self.canonical), before)
        rendered = held._render_binding(written)
        for line in (GENERATION, "13:49:57", "exact coverage: 3 of 4",
                     "fixture coverage: 4 of 4", "e4: no lawful home",
                     "codes: zero", "booking allowed: false",
                     "withheld: true", "Issue 2 open"):
            self.assertIn(line, rendered)

def _signed_final(**over):
    row = {
        "eventId": "sr:match:76937396", "home": "Manama Club",
        "away": "Al-Najma Manama", "league": "Premier League",
        "level": "Senior", "kickoff_wat": "2026-12-25 16:00:00+01:00",
        "verdict": "SELECTION", "market": "2nd Half - Home Team Total",
        "specifier": "total=0.5", "outcome": "Over 0.5", "odds": 1.58,
        "confidence": 62.0, "combined_score": 55.0,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "NOT_SUPPORTED",
        "gate_labels": ["audit_not_supported"],
        "lb_ev": -0.05, "lb_chance": 0.60, "ev_value": -5.0,
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": "NOT_SUPPORTED"}},
    }
    row.update(over)
    return row


class TestHeldCommit7(HeldFixture):
    """P7.1 to P7.8, lane616 commit 7."""

    def test_producer_held_mode_refuses_booking_delivery_and_canonical_write(self):
        import arbiter_producer
        run_dir = self.canonical
        before = held._hash_tree(run_dir)
        with mock.patch.object(
                arbiter_producer, "build",
                wraps=lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("held main must not build live"))):
            pass
        # Held main on an empty run folder refuses by name before
        # any canonical write, promotion, booking, or delivery.
        with self.assertRaises((ValueError, SystemExit)):
            arbiter_producer.main(
                ["--run-dir", str(run_dir), "--held"])
        self.assertEqual(held._hash_tree(run_dir), before)
        # A checker may not be injected into held mode: held
        # judgement is deterministic fallback, named degraded.
        with self.assertRaises(ValueError) as caught:
            arbiter_producer.build(
                str(run_dir), checker=lambda *a: None, held=True)
        self.assertIn("held", str(caught.exception))

    def test_held_envelope_codes_zero_booking_false_withheld_truthful(self):
        import arbiter_producer
        result = {"summary": {"model_fact_checks_ran": 0,
                              "deterministic_fallbacks": 2,
                              "judge_fallback_causes": {}},
                  "judge_contract": {"checker_injected": False}}
        envelope = arbiter_producer.held_envelope(result)
        self.assertTrue(envelope["held"])
        self.assertEqual(envelope["codes"], [])
        self.assertEqual(envelope["code_count"], 0)
        self.assertFalse(envelope["booking_allowed"])
        self.assertTrue(envelope["withheld"])
        held._scan_nested_codes(envelope)

    def test_held_checker_absence_prints_degraded_never_approval(self):
        import arbiter_producer
        result = {"summary": {"model_fact_checks_ran": 0,
                              "deterministic_fallbacks": 2,
                              "judge_fallback_causes": {}},
                  "judge_contract": {"checker_injected": False}}
        line = arbiter_producer.held_judge_line(result)
        self.assertIn("degraded", line)
        self.assertIn("not judge approval", line)
        self.assertNotIn("judge approved", line)
        rendered = held._render_binding(
            {"judge_line": line, "withheld": True, "limits": []})
        self.assertIn("degraded", rendered)
        self.assertIn("not judge approval", rendered)

    def test_held_forbidden_import_or_call_faults(self):
        record = held._record_import_boundary(
            ["json", "arbiter_producer", "slip_builder"])
        self.assertEqual(record["forbidden"], [])
        for name in ("book_slips_api", "delivery_ledger",
                     "send_telegram", "create_whatsapp_jobs",
                     "booking_journal", "arbiter_booking"):
            with self.assertRaises(held.HeldRefusal) as caught:
                held._record_import_boundary(["json", name])
            self.assertEqual(caught.exception.code,
                             "forbidden_import")
            self.assertEqual(caught.exception.field, name)
        with self.assertRaises(held.HeldRefusal):
            held._record_import_boundary(
                ["json"], calls=["book_slips_api.book"])

    def test_held_reviewer_limit_matrix_matches_governing_limits(self):
        rows = held._run_behaviour_probes()
        shapes = [row["shape"] for row in rows]
        self.assertEqual(shapes, [
            "copied stamp with no parity", "empty parity",
            "ok true no-identity parity",
            "no-identity ok false parity",
            "stored signed provenance with no distinct verdict",
            "forged parity beside unsigned verdict",
            "legacy identity without provenance",
            "explicit false provenance",
            "no parity beside signed real verdict",
            "thin exact", "thin cross-market",
            "NOT_SUPPORTED exact", "NOT_SUPPORTED cross-market",
            "NOT_SUPPORTED unsigned",
            "already-booked Overnight exception",
            "mirrored oracle thin drop beside slip admission "
            "thin exact label"])
        for row in rows:
            for field in ("surface", "expected", "label", "limit"):
                self.assertTrue(row[field], (row["shape"], field))
            self.assertIn(row["expected"],
                          ("admit labelled", "fence", "drop",
                           "exception only"))

    def test_held_thin_exact_label_beside_oracle_thin_drop(self):
        import oracle_views
        import slip_builder
        cfg = slip_builder.load_config()
        row = _signed_final(
            thin_data=True, evidence_verdict="SUPPORTED",
            gate_labels=["thin_data"],
            goal_verifier={"action": "KEEP", "evidence_audit": {
                "verdict": "SUPPORTED"}})
        ok, reasons = slip_builder.slip_admission(
            dict(row), cfg, "steady_5", verdict=row)
        self.assertTrue(ok, reasons)
        self.assertIn("thin_data",
                      slip_builder.slip_ranking_labels(
                          dict(row), cfg, "steady_5", verdict=row)
                      + list(row["gate_labels"]))
        # Mirrored oracle view drops the thin leg either way.
        self.assertIsNone(oracle_views._selection_leg(dict(row)))

    def test_held_not_supported_exact_label_and_penalty_not_fence(self):
        import release_gates
        import slip_builder
        cfg = slip_builder.load_config()
        row = _signed_final()
        ok, reasons = slip_builder.slip_admission(
            dict(row), cfg, "steady_5", verdict=row)
        self.assertTrue(ok, reasons)
        self.assertNotIn("audit_not_supported", reasons)
        self.assertIn("audit_not_supported",
                      slip_builder.slip_ranking_labels(
                          dict(row), cfg, "steady_5", verdict=row))
        self.assertGreaterEqual(
            slip_builder.penalty_pts(dict(row)), 25.0)
        disp = release_gates.audit_disposition(dict(row))
        self.assertEqual(disp["status"], "ok")
        self.assertIn("audit_not_supported", disp["reasons"])
        unsigned = _signed_final(arbiter_final=False, arbiter=None)
        ok, reasons = slip_builder.slip_admission(
            unsigned, cfg, "steady_5", verdict=unsigned)
        self.assertFalse(ok)
        self.assertIn("audit_not_supported", reasons)

    def test_held_binding_prints_exact_coverage_and_limits_in_full(self):
        binding = {
            "held": True, "codes": [], "code_count": 0,
            "booking_allowed": False, "withheld": True,
            "judge_line": "judge: degraded deterministic "
                          "fallback, not judge approval",
            "arithmetic": {
                "counts": {"signed": 27, "exact_covered": 16},
                "fixture_coverage": "26 of 27",
                "exact_coverage": "16 of 27",
                "exact_uncovered": ["e1"]},
            "exact_uncovered_reasons": {"e1": "no lawful home"},
            "verifier_failures": [], "verifier_warnings": [],
            "faults": [],
            "limits": ["copied stamp limit named",
                       "Issue 2 open until held proof"],
            "behaviour_probes": 16,
            "import_boundary": {"forbidden": []},
        }
        rendered = held._render_binding(binding)
        for line in ("held: true", "exact coverage: 16 of 27",
                     "fixture coverage: 26 of 27",
                     "e1: no lawful home", "degraded",
                     "not judge approval", "behaviour probes: 16",
                     "import boundary forbidden: none",
                     "limit: copied stamp limit named",
                     "limit: Issue 2 open until held proof",
                     "codes: zero", "booking allowed: false",
                     "withheld: true"):
            self.assertIn(line, rendered)


if __name__ == "__main__":
    unittest.main()
