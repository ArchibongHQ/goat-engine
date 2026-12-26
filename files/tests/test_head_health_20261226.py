import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FILES_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FILES_DIR))

HEAD = "a" * 40


def expected_hash(files_dir, names):
    digest = hashlib.sha256()
    for name in sorted(set(names) | {"gate_modules_manifest.json"}):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update((files_dir / name).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


class HeadHealthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.files = self.root / "files"
        (self.files / "engine").mkdir(parents=True)
        (self.files / "alpha.py").write_bytes(b"alpha\n")
        (self.files / "engine" / "beta.py").write_bytes(b"beta\n")
        self.write_manifest(["alpha.py"], ["engine/beta.py", "alpha.py"])
        self.content_hash = expected_hash(self.files, ["alpha.py", "engine/beta.py"])

    def tearDown(self):
        self.tmp.cleanup()

    def write_manifest(self, modules, closure):
        (self.files / "gate_modules_manifest.json").write_text(
            json.dumps({"modules": modules, "import_closure": closure}),
            encoding="utf-8",
        )

    def write_git_head(self, head=HEAD):
        git_dir = self.root / ".git"
        (git_dir / "refs" / "heads").mkdir(parents=True)
        (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (git_dir / "refs" / "heads" / "main").write_text(head + "\n", encoding="utf-8")

    def run_cli(self, head=HEAD, content_hash=None, extra=(), files_dir=None,
                cwd=None):
        cmd = [
            sys.executable,
            str(FILES_DIR / "head_health.py"),
            "--files-dir", str(files_dir or self.files),
            "--expected-head", head,
            "--expected-content-hash", content_hash or self.content_hash,
            *extra,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                              cwd=cwd)

    def test_ok_full_match_one_line(self):
        self.write_git_head()
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("HEAD_HEALTH OK "))
        self.assertIn("head=" + HEAD, lines[0])
        self.assertIn("files=2", lines[0])
        self.assertIn("content_hash=" + self.content_hash, lines[0])
        self.assertEqual(result.stderr, "")

    def test_no_git_dir_still_checks_content(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("head=absent", result.stdout)

    def test_content_mismatch_stops(self):
        (self.files / "alpha.py").write_bytes(b"changed\n")
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("HEAD_HEALTH STOP reason=content_hash_mismatch", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)

    def test_head_mismatch_stops(self):
        self.write_git_head("b" * 40)
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=head_mismatch", result.stdout)

    def test_missing_manifest_file_stops_named(self):
        (self.files / "engine" / "beta.py").unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=missing_file", result.stdout)
        self.assertIn("engine/beta.py", result.stdout)

    def test_unsafe_manifest_name_stops(self):
        self.write_manifest(["../outside.py"], [])
        result = self.run_cli(content_hash="0" * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=unsafe_manifest_name", result.stdout)

    def test_symlink_manifest_file_stops(self):
        target = self.root / "outside.py"
        target.write_bytes(b"outside\n")
        (self.files / "alpha.py").unlink()
        os.symlink(target, self.files / "alpha.py")
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=not_regular_file", result.stdout)

    def test_symlink_parent_directory_stops(self):
        outside = self.root / "outside_engine"
        outside.mkdir()
        (outside / "beta.py").write_bytes(b"beta\n")
        (self.files / "engine" / "beta.py").unlink()
        (self.files / "engine").rmdir()
        os.symlink(outside, self.files / "engine")
        result = self.run_cli()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=not_regular_file", result.stdout)
        self.assertIn("engine/beta.py", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)

    def test_bad_expected_values_stop(self):
        result = self.run_cli(head="short")
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=bad_expected_head", result.stdout)
        result = self.run_cli(content_hash="xyz")
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=bad_expected_content_hash", result.stdout)

    def test_stop_line_cannot_be_split_by_input(self):
        result = self.run_cli(head="bad\nHEAD_HEALTH OK forged")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertNotIn("HEAD_HEALTH OK", result.stdout)

    def test_explicit_checkout_without_git_stops(self):
        result = self.run_cli(extra=("--checkout", str(self.root)))
        self.assertEqual(result.returncode, 1)
        self.assertIn("reason=checkout_head_missing", result.stdout)

    def test_symlink_files_dir_root_stops(self):
        link = self.root / "files_link"
        os.symlink(self.files, link)
        result = self.run_cli(files_dir=link)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=symlink_path", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)

    def test_symlink_manifest_stops(self):
        link = self.files / "manifest_link.json"
        os.symlink(self.files / "gate_modules_manifest.json", link)
        result = self.run_cli(extra=("--manifest", str(link)))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=symlink_path", result.stdout)

    def test_manifest_outside_files_dir_stops(self):
        outside = self.root / "outside_manifest.json"
        outside.write_bytes((self.files / "gate_modules_manifest.json").read_bytes())
        result = self.run_cli(extra=("--manifest", str(outside)))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=manifest_outside_files_dir", result.stdout)

    def test_symlink_checkout_stops(self):
        self.write_git_head()
        link = self.root / "checkout_link"
        os.symlink(self.root, link)
        result = self.run_cli(extra=("--checkout", str(link)))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=symlink_path", result.stdout)

    def assert_symlink_stop(self, result):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=symlink_path", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertEqual(result.stderr, "")

    def test_files_dir_through_root_link_sub_dotdot_stops(self):
        link = self.root / "files_link"
        os.symlink(self.files, link)
        self.assert_symlink_stop(self.run_cli(files_dir=link / "engine" / ".."))

    def test_checkout_through_link_sub_dotdot_stops(self):
        self.write_git_head()
        link = self.root / "checkout_link"
        os.symlink(self.root, link)
        result = self.run_cli(extra=("--checkout", str(link / "files" / "..")))
        self.assert_symlink_stop(result)

    def test_linked_parent_of_files_root_stops(self):
        link = self.root / "parent_link"
        os.symlink(self.root, link)
        self.assert_symlink_stop(self.run_cli(files_dir=link / "files"))

    def test_manifest_through_inner_link_dir_stops(self):
        os.symlink(self.files, self.files / "inner_link")
        manifest = self.files / "inner_link" / "gate_modules_manifest.json"
        result = self.run_cli(extra=("--manifest", str(manifest)))
        self.assert_symlink_stop(result)

    def test_lawful_dotdot_spellings_pass(self):
        self.write_git_head()
        manifest = self.files / "engine" / ".." / "gate_modules_manifest.json"
        result = self.run_cli(
            files_dir=self.files / "engine" / "..",
            extra=("--manifest", str(manifest),
                   "--checkout", str(self.root / "files" / "..")),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("HEAD_HEALTH OK ", result.stdout)

    def test_trailing_newline_expected_values_stop(self):
        result = self.run_cli(head=HEAD + "\n")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=bad_expected_head", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        result = self.run_cli(content_hash=self.content_hash + "\n")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reason=bad_expected_content_hash", result.stdout)

    def make_loop(self):
        loop = self.root / "loop"
        os.symlink(loop, loop)
        return loop

    def test_symlink_loop_files_dir_stops_named(self):
        self.assert_symlink_stop(self.run_cli(files_dir=self.make_loop()))

    def test_symlink_loop_with_subdirectory_stops_named(self):
        self.assert_symlink_stop(
            self.run_cli(files_dir=self.make_loop() / "engine"))

    def test_symlink_loop_manifest_stops_named(self):
        result = self.run_cli(extra=("--manifest", str(self.make_loop())))
        self.assert_symlink_stop(result)

    def test_symlink_loop_checkout_stops_named(self):
        result = self.run_cli(extra=("--checkout", str(self.make_loop())))
        self.assert_symlink_stop(result)

    def test_relative_explicit_spellings_stop_named(self):
        self.write_git_head()
        self.assert_symlink_stop(
            self.run_cli(files_dir=Path("files"), cwd=self.root))
        result = self.run_cli(
            extra=("--manifest", "files/gate_modules_manifest.json"),
            cwd=self.root)
        self.assert_symlink_stop(result)
        result = self.run_cli(extra=("--checkout", "."), cwd=self.root)
        self.assert_symlink_stop(result)

    def test_relative_under_linked_working_directory_stops_named(self):
        self.write_git_head()
        link = self.root.parent / (self.root.name + "_link")
        os.symlink(self.root, link)
        self.addCleanup(lambda: link.unlink(missing_ok=True))
        self.assert_symlink_stop(
            self.run_cli(files_dir=Path("files"), cwd=link))

    def test_no_writes(self):
        before = {
            str(p.relative_to(self.root)): p.stat().st_mtime_ns
            for p in self.root.rglob("*") if p.is_file()
        }
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        after = {
            str(p.relative_to(self.root)): p.stat().st_mtime_ns
            for p in self.root.rglob("*") if p.is_file()
        }
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
