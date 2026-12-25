"""Lane616 commit 1 probes P1.1 to P1.8 for the held Arbiter wrapper.

Every probe asserts refusal before held writes, canonical hashes unchanged,
codes zero, and the named field or path in the fault.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import held_arbiter_reflection as held

REPO = Path(__file__).resolve().parents[2]
GENERATION = "2026-12-25-main-134957-470e9ec4"
GEN_RECORD = "board_generation.json"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class HeldFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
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
        with mock.patch.dict(os.environ,
                             {"GOAT_RUN_DIR": "/tmp/ambient",
                              "SECRET_SHAPED": "never-carried"}, clear=False):
            os.environ.pop(held.PINNED_MARKER, None)
            with mock.patch.object(held.os, "execve", fake_execve):
                with self.assertRaises(RuntimeError):
                    held._pinned_reexec(
                        ["--held-input", str(self.held_input)],
                        REPO / "files", scratch)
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

    def test_held_transitive_module_drift_refuses(self):
        head = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
        tree = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD^{tree}"],
            text=True).strip()
        binding = held._bind_checkout_and_modules(REPO, head, tree)
        self.assertIn("held_arbiter_reflection", binding["modules"])
        drifted = dict(binding["modules"])
        drifted["held_arbiter_reflection"] = "0" * 64
        fault = self.assert_refusal(
            "module_drift", held._bind_checkout_and_modules,
            REPO, head, tree, drifted)
        self.assertIn("held_arbiter_reflection", fault.field)
        rogue = types.ModuleType("rogue_held_module")
        rogue.__file__ = str(self.canonical / "rogue.py")
        with mock.patch.dict(sys.modules, {"rogue_held_module": rogue}):
            self.assert_refusal(
                "module_outside_repository", held._bind_checkout_and_modules,
                REPO, head, tree)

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
        with mock.patch.dict(os.environ, {held.PINNED_MARKER: "1"}):
            with mock.patch("sys.stdout") as stdout:
                code = held.main([
                    "--repo", str(REPO),
                    "--held-input", str(self.held_input),
                    "--held-output", str(self.held_output),
                    "--canonical", str(self.canonical),
                    "--expected-head", head,
                    "--expected-tree", tree,
                    "--expected-generation", GENERATION,
                    "--generation-record", GEN_RECORD,
                    "--expected-inventory", str(inventory_path),
                ])
        self.assertEqual(code, 0)
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        result = json.loads(printed)
        self.assertEqual(result["codes"], [])
        self.assertEqual(result["code_count"], 0)
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(result["held"])
        self.assertEqual(held._hash_tree(self.canonical),
                         self.canonical_before)


if __name__ == "__main__":
    unittest.main()
