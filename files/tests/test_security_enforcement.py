"""Security Enforcement scanner proof.

Planted fake secrets exist only inside temporary directories created
by these tests and are assembled at run time, so this file itself
carries no secret shape for the scanner to find.
"""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCANNER = os.path.join(os.path.dirname(os.path.dirname(HERE)),
                       ".security", "security_enforcement.py")
spec = importlib.util.spec_from_file_location("security_enforcement",
                                              SCANNER)
se = importlib.util.module_from_spec(spec)
spec.loader.exec_module(se)
TODAY = datetime.date(2026, 12, 24)


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class ScannerTest(unittest.TestCase):
    def outside_checkout_parent(self):
        # The suite runner may point the temporary folder inside
        # this checkout. Choose a parent outside this repository
        # and outside every other git checkout, and prove that
        # choice with a git probe, so a case that means to prove
        # the outside checkout shape does not depend on the
        # runner temporary folder location.
        repo_root = os.path.realpath(
            os.path.dirname(os.path.dirname(HERE)))
        candidates = []
        for candidate in ("/tmp", os.path.expanduser("~"),
                          tempfile.gettempdir()):
            real = os.path.realpath(candidate)
            if real not in candidates and os.path.isdir(real):
                candidates.append(real)
        clean_env = {name: value
                     for name, value in os.environ.items()
                     if not name.startswith("GIT_")}

        def outside_every_checkout(candidate):
            if candidate == repo_root or os.path.commonpath(
                    [candidate, repo_root]) == repo_root:
                return False
            probe = subprocess.run(
                ["git", "-C", candidate, "rev-parse",
                 "--show-toplevel"],
                capture_output=True, env=clean_env)
            return probe.returncode != 0

        parent = next(
            (candidate for candidate in candidates
             if outside_every_checkout(candidate)),
            None)
        if parent is None:
            self.fail(
                "no temporary parent outside every git checkout "
                "is available, so the outside checkout case "
                "cannot be proven in this environment")
        return parent

    def test_clean_fixture_ships(self):
        with tempfile.TemporaryDirectory(
                dir=self.outside_checkout_parent()) as root:
            write(root, "app.py",
                  "import os\nKEY = os.environ['SERVICE_KEY']\n"
                  "URL = 'https://example.org'\n")
            result = se.scan(root, today=TODAY)
            self.assertEqual(result["findings"], [])
            # No git checkout in a temporary folder, so the honest
            # verdict is warnings, never a bare ship.
            self.assertEqual(result["verdict"],
                             "ship with named warnings")
            self.assertEqual(result["exit_code"], 1)
            self.assertEqual(result["scope"]["files_scanned"], 1)
            self.assertEqual(result["head"], "")
            self.assertIn("scan root is not a git checkout",
                          " ".join(result["warnings"]))

    def test_planted_fake_secret_blocks_and_never_prints_value(self):
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as root:
            write(root, "leak.py", "TOKEN = '" + fake + "'\n")
            result = se.scan(root, today=TODAY)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 2)
            self.assertGreaterEqual(result["by_severity"]["critical"], 1)
            rendered = se.render_text(result) + json.dumps(result)
            self.assertNotIn(fake, rendered)
            finding = result["findings"][0]
            self.assertEqual(finding["path"], "leak.py")
            self.assertEqual(finding["line"], 1)

    def test_secret_file_named_never_opened(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, ".env", "WHATEVER=not-read-by-the-scanner\n")
            write(root, ".env.example", "WHATEVER=\n")
            result = se.scan(root, today=TODAY)
            rules = [f["rule"] for f in result["findings"]]
            self.assertEqual(rules, ["SEC-ENV-FILE"])
            self.assertEqual(
                result["scope"]["secret_files_named_not_opened"], 1)
            self.assertNotIn("not-read-by-the-scanner",
                             se.render_text(result))

    def test_baseline_needs_reason_expiry_reviewer(self):
        line = "value = " + "ev" + "al(user_text)\n"
        with tempfile.TemporaryDirectory() as root:
            write(root, "run.py", line)
            first = se.scan(root, today=TODAY)
            finding = first["findings"][0]
            self.assertEqual(finding["rule"], "SEC-EVAL-EXEC")
            entry = {"rule": finding["rule"], "path": finding["path"],
                     "fingerprint": finding["fingerprint"],
                     "reason": "fixture parser, reviewed by hand",
                     "expiry": "2027-01-31", "reviewer": "second pair"}
            baseline = write(root, "baseline.json",
                             json.dumps({"entries": [entry]}))
            covered = se.scan(root, baseline, today=TODAY)
            self.assertEqual(covered["findings"], [])
            self.assertEqual(len(covered["baselined"]), 1)
            entry["expiry"] = "2026-12-01"
            write(root, "baseline.json", json.dumps({"entries": [entry]}))
            expired = se.scan(root, baseline, today=TODAY)
            self.assertEqual(expired["verdict"], "do not ship")
            self.assertIn("SEC-BASELINE",
                          [f["rule"] for f in expired["findings"]])
            del entry["reviewer"]
            entry["expiry"] = "2027-01-31"
            write(root, "baseline.json", json.dumps({"entries": [entry]}))
            incomplete = se.scan(root, baseline, today=TODAY)
            self.assertEqual(incomplete["verdict"], "do not ship")

    def test_inline_allow_needs_rule_and_reason(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "run.py",
                  "value = eval(text)  # security-allow: SEC-EVAL-EXEC "
                  "own fixture text only\n"
                  "other = eval(text)  # security-allow: SEC-EVAL-EXEC\n")  # security-allow: SEC-EVAL-EXEC fixture string proving a reasonless allow fails
            result = se.scan(root, today=TODAY)
            self.assertEqual(result["scope"]["inline_allows"], 1)
            self.assertEqual(len(result["findings"]), 1)
            self.assertEqual(result["findings"][0]["line"], 2)

    def test_placeholder_secret_is_not_a_finding(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "config.py",
                  "api_key = 'your-api-key-placeholder-value'\n")
            result = se.scan(root, today=TODAY)
            self.assertEqual(result["findings"], [])

    def test_exact_head_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "app.py", "VALUE = 1\n")
            result = se.scan(root, expect_head="0" * 40, today=TODAY)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 3)

    def test_sink_names_in_strings_and_js_helpers_are_not_sinks(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "guard.py",
                  "BANNED = ('eval' + '(', 'exec' + '(')\n"
                  "value = eval(text)\n")
            write(root, "tools.mjs",
                  "const exec = (tool, args) => run(tool, args);\n"
                  "exec('board', {});\n"
                  "const made = new Function('return 1');\n"
                  "spawn(cmd, { shell: tr" + "ue });\n")
            result = se.scan(root, today=TODAY)
            sinks = [(f["path"], f["line"]) for f in result["findings"]
                     if f["rule"] == "SEC-EVAL-EXEC"]
            self.assertEqual(sinks, [("guard.py", 2), ("tools.mjs", 3)])
            shells = [(f["path"], f["line"]) for f in result["findings"]
                      if f["rule"] == "SEC-SHELL-TRUE"]
            self.assertEqual(shells, [("tools.mjs", 4)])

    def test_reserved_http_hosts_are_not_plaintext_exposure(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "urls.py",
                  "A = 'http://localhost:8788/health'\n"
                  "B = 'http://paperclip:3100/api'\n"
                  "C = 'http://hooks.example.com/x'\n"
                  "D = 'http://upstream.invalid:3128'\n"
                  "E = 'http://real-service.example.org/x'\n"
                  "F = 'http://" + "api.realvendor.io/x'\n")
            result = se.scan(root, today=TODAY)
            lows = [f["line"] for f in result["findings"]
                    if f["rule"] == "SEC-PLAINTEXT-HTTP"]
            self.assertEqual(lows, [6])

    def git(self, root, *args):
        subprocess.run(
            ["git", "-C", root, "-c", "user.email=test@example.org",
             "-c", "user.name=Scanner Test",
             "-c", "commit.gpgsign=false"] + list(args),
            check=True, capture_output=True, text=True)

    def test_tracked_only_ignores_residue_but_tracked_secret_blocks(self):
        # Lane 58 gate defect: ignored scanner-test residue under a
        # tmp folder and an untracked worktrees folder failed the
        # local gate on an otherwise clean exact head. Tracked-only
        # scope is the git index, so residue cannot fail the head,
        # while a planted secret in a tracked file still blocks.
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, ".gitignore", "tmp/\n")
            self.git(root, "add", "app.py", ".gitignore")
            self.git(root, "commit", "-q", "-m", "clean fixture")
            write(root, "tmp/planted.py", "TOKEN = '" + fake + "'\n")
            write(root, "worktrees/nested/planted.py",
                  "TOKEN = '" + fake + "'\n")
            write(root, "loose.py", "TOKEN = '" + fake + "'\n")
            tracked = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(tracked["findings"], [])
            self.assertEqual(tracked["scope_mode"], "tracked")
            self.assertEqual(tracked["scope"]["files_seen"], 2)
            self.assertFalse(tracked["dirty"])
            self.assertEqual(tracked["verdict"], "ship")
            self.assertEqual(tracked["exit_code"], 0)
            self.assertEqual(tracked["tracked_scope"],
                             "repository_root")
            self.assertIn(
                "Scope (tracked blobs only (repository root), "
                "stage zero index):",
                se.render_text(tracked))
            whole = se.scan(root, today=TODAY)
            self.assertEqual(whole["verdict"], "do not ship")
            write(root, "leak.py", "TOKEN = '" + fake + "'\n")
            self.git(root, "add", "leak.py")
            blocked = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(blocked["verdict"], "do not ship")
            self.assertEqual(blocked["exit_code"], 2)
            self.assertGreaterEqual(
                blocked["by_severity"]["critical"], 1)
            self.assertEqual(
                [f["path"] for f in blocked["findings"]
                 if f["severity"] == "critical"], ["leak.py"])
            self.assertNotIn(fake, se.render_text(blocked))

    def test_tracked_only_zero_files_warns_not_clean_ship(self):
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            self.git(root, "add", "app.py")
            self.git(root, "commit", "-q", "-m", "clean fixture")
            loose = os.path.join(root, "loose")
            write(root, "loose/note.py", "VALUE = 2\n")
            result = se.scan(loose, today=TODAY, tracked_only=True,
                             tracked_subfolder=True)
            self.assertEqual(result["scope"]["files_seen"], 0)
            self.assertEqual(result["tracked_scope"], "subfolder")
            self.assertEqual(result["verdict"],
                             "ship with named warnings")
            self.assertEqual(result["exit_code"], 1)
            self.assertIn("zero tracked files",
                          " ".join(result["warnings"]))

    def test_tracked_subfolder_scope_must_be_explicit(self):
        # Lane 73 exact-head defect: the suite runner points the
        # temporary folder inside this checkout, so a folder that
        # is not itself a checkout still discovers the parent git
        # repository. An implicit subfolder scope read zero tracked
        # files and only warned. The root must now be the git top
        # level unless the caller names a subfolder scope.
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, "pkg/clean.py", "VALUE = 2\n")
            self.git(root, "add", "app.py", "pkg/clean.py")
            self.git(root, "commit", "-q", "-m", "clean fixture")
            pkg = os.path.join(root, "pkg")

            implicit = se.scan(pkg, today=TODAY, tracked_only=True)
            self.assertEqual(implicit["verdict"], "do not ship")
            self.assertEqual(implicit["exit_code"], 3)
            self.assertEqual(implicit["scope"]["files_scanned"], 0)
            self.assertIn("not the git top level",
                          implicit["warnings"][0])
            self.assertIn("--tracked-subfolder",
                          implicit["warnings"][0])
            self.assertIsNone(implicit["tracked_scope"])
            self.assertIsNone(implicit["dirty"])
            self.assertIn("refused, nothing scanned",
                          se.render_text(implicit))

            explicit = se.scan(pkg, today=TODAY, tracked_only=True,
                               tracked_subfolder=True)
            self.assertEqual(explicit["verdict"], "ship")
            self.assertEqual(explicit["exit_code"], 0)
            self.assertEqual(explicit["tracked_scope"], "subfolder")
            self.assertEqual(explicit["scope"]["files_seen"], 1)
            self.assertIn(
                "Scope (tracked blobs only (explicit subfolder), "
                "stage zero index):",
                se.render_text(explicit))

            write(root, "pkg/leak.py", "TOKEN = '" + fake + "'\n")
            self.git(root, "add", "pkg/leak.py")
            blocked = se.scan(pkg, today=TODAY, tracked_only=True,
                              tracked_subfolder=True)
            self.assertEqual(blocked["verdict"], "do not ship")
            self.assertEqual(blocked["exit_code"], 2)
            self.assertEqual(
                [f["path"] for f in blocked["findings"]
                 if f["severity"] == "critical"], ["pkg/leak.py"])
            self.assertNotIn(fake, se.render_text(blocked))

            cli_implicit = subprocess.run(
                [sys.executable, SCANNER, "scan", pkg,
                 "--tracked-only", "--today", TODAY.isoformat()],
                capture_output=True, text=True)
            self.assertEqual(cli_implicit.returncode, 3)
            self.assertIn("not the git top level", cli_implicit.stdout)

            cli_explicit = subprocess.run(
                [sys.executable, SCANNER, "scan", pkg,
                 "--tracked-only", "--tracked-subfolder",
                 "--today", TODAY.isoformat()],
                capture_output=True, text=True)
            self.assertEqual(cli_explicit.returncode, 2)
            self.assertIn("explicit subfolder", cli_explicit.stdout)

            cli_unpaired = subprocess.run(
                [sys.executable, SCANNER, "scan", pkg,
                 "--tracked-subfolder"],
                capture_output=True, text=True)
            self.assertEqual(cli_unpaired.returncode, 3)
            self.assertIn("--tracked-subfolder needs --tracked-only",
                          cli_unpaired.stderr)

            unpaired = se.scan(pkg, today=TODAY,
                               tracked_subfolder=True)
            self.assertEqual(unpaired["verdict"], "do not ship")
            self.assertEqual(unpaired["exit_code"], 3)
            self.assertIn("needs tracked-only scope",
                          unpaired["warnings"][0])

    def test_git_environment_cannot_move_tracked_scope(self):
        # Inherited git environment from a hook or parent process
        # must not move the repository, index or object store a
        # tracked scan reads while the report claims repository
        # scope. Every git call runs with that environment removed.
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as td:
            clean = os.path.join(td, "clean")
            outside = os.path.join(td, "outside")
            os.makedirs(clean)
            os.makedirs(outside)
            self.git(clean, "init", "-q")
            write(clean, "app.py", "VALUE = 1\n")
            self.git(clean, "add", "app.py")
            self.git(clean, "commit", "-q", "-m", "clean fixture")
            write(outside, "leak.py", "TOKEN = '" + fake + "'\n")
            moved = {
                "GIT_DIR": os.path.join(clean, ".git"),
                "GIT_WORK_TREE": outside,
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "core.worktree",
                "GIT_CONFIG_VALUE_0": outside,
            }
            with mock.patch.dict(os.environ, moved):
                result = se.scan(outside, today=TODAY,
                                 tracked_only=True)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 3)
            self.assertIsNone(result["tracked_scope"])

            write(clean, "leak.py", "TOKEN = '" + fake + "'\n")
            self.git(clean, "add", "leak.py")
            empty_index = write(td, "empty-index", "")
            with mock.patch.dict(
                    os.environ, {"GIT_INDEX_FILE": empty_index}):
                blocked = se.scan(clean, today=TODAY,
                                  tracked_only=True)
            self.assertEqual(blocked["verdict"], "do not ship")
            self.assertEqual(blocked["exit_code"], 2)
            self.assertEqual(blocked["scope"]["files_seen"], 2)

            self.git(clean, "rm", "-q", "--cached", "leak.py")
            os.remove(os.path.join(clean, "leak.py"))
            write(clean, "app.py", "VALUE = 2\n")
            empty_objects = os.path.join(td, "empty-objects")
            os.makedirs(empty_objects)
            with mock.patch.dict(
                    os.environ,
                    {"GIT_OBJECT_DIRECTORY": empty_objects,
                     "GIT_ALTERNATE_OBJECT_DIRECTORIES":
                     empty_objects}):
                dirty = se.scan(clean, today=TODAY,
                                tracked_only=True)
            self.assertTrue(dirty["dirty"])
            self.assertEqual(dirty["verdict"],
                             "ship with named warnings")
            self.assertIn("working tree is dirty",
                          " ".join(dirty["warnings"]))

            # A replacement reference namespace must not make a
            # staged difference from the expected head read clean.
            self.git(clean, "add", "app.py")
            self.git(clean, "commit", "-q", "-m", "second value")
            heads = subprocess.run(
                ["git", "-C", clean, "rev-list", "HEAD"],
                check=True, capture_output=True, text=True)
            second, first = heads.stdout.split()
            self.git(clean, "update-ref",
                     "refs/replace-custom/" + first, second)
            self.git(clean, "reset", "-q", "--soft", first)
            with mock.patch.dict(
                    os.environ,
                    {"GIT_REPLACE_REF_BASE": "refs/replace-custom/",
                     "GIT_GRAFT_FILE": empty_index,
                     "GIT_SHALLOW_FILE": empty_index,
                     "GIT_QUARANTINE_PATH": empty_objects,
                     "GIT_EXEC_PATH": empty_objects}):
                replaced = se.scan(clean, expect_head=first,
                                   today=TODAY, tracked_only=True)
            self.assertEqual(replaced["head"], first)
            self.assertTrue(replaced["dirty"])
            self.assertEqual(replaced["verdict"],
                             "ship with named warnings")
            self.assertEqual(replaced["exit_code"], 1)

            # The standard replacement namespace inside the
            # checkout reaches the same false clean result unless
            # replacement objects are disabled on every git call.
            self.git(clean, "update-ref",
                     "refs/replace/" + first, second)
            standard = se.scan(clean, expect_head=first,
                               today=TODAY, tracked_only=True)
            self.assertEqual(standard["head"], first)
            self.assertTrue(standard["dirty"])
            self.assertEqual(standard["verdict"],
                             "ship with named warnings")
            self.assertEqual(standard["exit_code"], 1)

    def test_tracked_scan_reads_blobs_not_working_tree(self):
        # Hidden index flags refuse the tracked scan outright,
        # because they hide working tree differences from the
        # dirty judgement. Encoding attributes and staged content
        # can separate working tree bytes from committed bytes, so
        # tracked scope reads blobs: the exact commit when a head
        # is named, otherwise the stage zero index, with unmerged
        # stages refused.
        fake = "ghp_" + "A1b2C3d4" * 4
        secret = "TOKEN = '" + fake + "'\n"
        clean = "VALUE = 1\n"

        def make_repo(td, name, files):
            root = os.path.join(td, name)
            os.makedirs(root)
            self.git(root, "init", "-q")
            for rel, text in files.items():
                write(root, rel, text)
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True)
            return root, head.stdout.strip()

        with tempfile.TemporaryDirectory() as td:
            root, head = make_repo(td, "assume", {"leak.py": secret})
            self.git(root, "update-index", "--assume-unchanged",
                     "leak.py")
            write(root, "leak.py", clean)
            for expect in (head, None):
                result = se.scan(root, expect_head=expect,
                                 today=TODAY, tracked_only=True)
                self.assertEqual(result["verdict"], "do not ship")
                self.assertEqual(result["exit_code"], 3)
                self.assertIsNone(result["tracked_source"])
                self.assertIn("assume-unchanged",
                              " ".join(result["warnings"]))
                self.assertIn("leak.py",
                              " ".join(result["warnings"]))

            root, head = make_repo(
                td, "skip", {"pkg/leak.py": secret, "app.py": clean})
            self.git(root, "update-index", "--skip-worktree",
                     "pkg/leak.py")
            write(root, "pkg/leak.py", clean)
            present = se.scan(root, expect_head=head, today=TODAY,
                              tracked_only=True)
            self.assertEqual(present["exit_code"], 3)
            self.assertIn("skip-worktree",
                          " ".join(present["warnings"]))
            os.remove(os.path.join(root, "pkg", "leak.py"))
            absent = se.scan(root, expect_head=head, today=TODAY,
                             tracked_only=True)
            self.assertEqual(absent["exit_code"], 3)
            self.assertIn("pkg/leak.py",
                          " ".join(absent["warnings"]))

            root, head = make_repo(
                td, "sparse", {"pkg/leak.py": secret,
                               "app.py": clean})
            self.git(root, "sparse-checkout", "set", "--no-cone",
                     "/app.py")
            self.assertFalse(os.path.exists(
                os.path.join(root, "pkg", "leak.py")))
            sparse = se.scan(root, expect_head=head, today=TODAY,
                             tracked_only=True)
            self.assertEqual(sparse["exit_code"], 3)
            self.assertIn("skip-worktree",
                          " ".join(sparse["warnings"]))

            root = os.path.join(td, "encoding")
            os.makedirs(root)
            self.git(root, "init", "-q")
            write(root, "leak.py", secret)
            self.git(root, "add", "leak.py")
            write(root, ".gitattributes",
                  "leak.py working-tree-encoding=UTF-16LE\n")
            self.git(root, "add", ".gitattributes")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            os.remove(os.path.join(root, "leak.py"))
            self.git(root, "checkout", "--", "leak.py")
            with open(os.path.join(root, "leak.py"), "rb") as handle:
                self.assertIn(b"\x00", handle.read())
            encoded = se.scan(root, expect_head=head, today=TODAY,
                              tracked_only=True)
            self.assertEqual(encoded["exit_code"], 2)
            self.assertGreaterEqual(
                encoded["by_severity"]["critical"], 1)

            root, _head = make_repo(td, "staged", {"app.py": clean})
            write(root, "leak.py", secret)
            self.git(root, "add", "leak.py")
            write(root, "leak.py", clean)
            staged = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(staged["exit_code"], 2)
            self.assertEqual(staged["tracked_source"], "index")
            self.assertTrue(staged["dirty"])

            root, _head = make_repo(td, "unmerged",
                                    {"app.py": "VALUE = 1\n"})
            self.git(root, "checkout", "-q", "-b", "side")
            write(root, "app.py", "VALUE = 2\n")
            self.git(root, "commit", "-q", "-a", "-m", "side")
            self.git(root, "checkout", "-q", "-")
            write(root, "app.py", "VALUE = 3\n")
            self.git(root, "commit", "-q", "-a", "-m", "main")
            merge = subprocess.run(
                ["git", "-C", root, "-c",
                 "user.email=test@example.org", "-c",
                 "user.name=Scanner Test", "merge", "side"],
                capture_output=True, text=True)
            self.assertNotEqual(merge.returncode, 0)
            unmerged = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(unmerged["verdict"], "do not ship")
            self.assertEqual(unmerged["exit_code"], 3)
            self.assertIn("unmerged", " ".join(unmerged["warnings"]))

    def test_lfs_pointer_null_bytes_and_missing_blob(self):
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "lfs")
            os.makedirs(root)
            self.git(root, "init", "-q")
            write(root, "data.json",
                  "version https://git-lfs.github.com/spec/v1\n"
                  "oid sha256:" + "a" * 64 + "\n"
                  "size 176000000\n")
            write(root, "data2.json",
                  "version https://git-lfs.github.com/spec/v1\n"
                  "ext-0-foo bar\n"
                  "oid sha256:" + "b" * 64 + "\n"
                  "size 42\n")
            write(root, "data3.json",
                  "version https://hawser.github.com/spec/v1\n"
                  "oid sha256:" + "c" * 64 + "\n"
                  "size 42\n"
                  "x-preserved yes\n")
            write(root, "data4.json",
                  "version https://git-lfs.github.com/spec/v1\n"
                  "oid sha256:" + "d" * 64 + "\n"
                  "size 42\n"
                  "x-preserved.key yes\n")
            write(root, "data5.json",
                  "version https://git-lfs.github.com/spec/v1\n"
                  "oid sha256:" + "e" * 64 + "\n"
                  "size 42\n"
                  "x-note two words\n")
            write(root, "app.py", "VALUE = 1\n")
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            result = se.scan(root, expect_head=head.upper(),
                             today=TODAY, tracked_only=True)
            self.assertEqual(result["head"], head)
            self.assertEqual(result["exit_code"], 1)
            self.assertEqual(
                result["scope"]["skipped_lfs_pointer"], 5)
            self.assertEqual(result["scope"]["files_scanned"], 1)
            self.assertIn("git lfs pointer not scanned: data.json",
                          result["coverage_gaps"])
            self.assertIn("git lfs pointer not scanned: data2.json",
                          result["coverage_gaps"])
            self.assertIn("git lfs pointer not scanned: data3.json",
                          result["coverage_gaps"])

            root = os.path.join(td, "utf16")
            os.makedirs(root)
            self.git(root, "init", "-q")
            with open(os.path.join(root, "leak.py"), "wb") as handle:
                handle.write(
                    ("TOKEN = '" + fake + "'\n").encode("utf-16-le"))
            self.git(root, "add", "leak.py")
            self.git(root, "commit", "-q", "-m", "fixture")
            encoded = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(encoded["exit_code"], 1)
            self.assertEqual(encoded["scope"]["files_scanned"], 0)
            self.assertEqual(encoded["scope"]["undecodable"], 1)
            self.assertIn("null bytes",
                          " ".join(encoded["coverage_gaps"]))

            root = os.path.join(td, "missing")
            os.makedirs(root)
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            self.git(root, "add", "app.py")
            self.git(root, "commit", "-q", "-m", "fixture")
            self.git(root, "update-index", "--add", "--cacheinfo",
                     "100644," + "1" * 40 + ",ghost.py")
            missing = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(missing["verdict"], "do not ship")
            self.assertEqual(missing["exit_code"], 3)
            self.assertIn("could not read a tracked blob",
                          " ".join(missing["warnings"]))

    def test_malformed_baseline_date_and_spaced_function(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "app.py", "VALUE = 1\n")
            cases = [
                "[]",
                json.dumps({"entries": ["not-an-object"]}),
                json.dumps({"entries": [{
                    "rule": "SEC-X", "path": "app.py",
                    "fingerprint": "abc", "reason": "reviewed",
                    "expiry": 20270131, "reviewer": "second pair"}]}),
                json.dumps({"entries": {"rule": "SEC-X"}}),
            ]
            for index, content in enumerate(cases):
                baseline = write(root, "baseline-%d.json" % index,
                                 content)
                result = se.scan(root, baseline, today=TODAY)
                self.assertEqual(result["verdict"], "do not ship")
                self.assertEqual(result["exit_code"], 2)
                self.assertEqual(result["by_severity"]["high"], 1)
                self.assertEqual(result["findings"][0]["rule"],
                                 "SEC-BASELINE")
            cli = subprocess.run(
                [sys.executable, SCANNER, "scan", root,
                 "--today", "not-a-date"],
                capture_output=True, text=True)
            self.assertEqual(cli.returncode, 3)
            self.assertIn("--today", cli.stderr)
            self.assertNotIn("Traceback", cli.stderr)

            # A baseline can never cover its own problem finding,
            # even when the entry names the baseline path exactly
            # as the callers pass it.
            write(root, "baseline.json", json.dumps({"entries": [
                {"rule": "SEC-BASELINE", "path": "baseline.json",
                 "fingerprint": "baseline-invalid",
                 "reason": "reviewed", "expiry": "2027-01-31",
                 "reviewer": "second pair"},
                "not-an-object"]}))
            self_cover = subprocess.run(
                [sys.executable, SCANNER, "scan", ".",
                 "--baseline", "baseline.json"],
                cwd=root, capture_output=True, text=True)
            self.assertEqual(self_cover.returncode, 2)
            self.assertIn("SEC-BASELINE", self_cover.stdout)
            self.assertNotIn("Traceback", self_cover.stderr)

            # A deeply nested baseline is a high finding, never a
            # traceback with the warnings exit code callers accept.
            write(root, "baseline.json",
                  "[" * 100000 + "]" * 100000)
            nested = subprocess.run(
                [sys.executable, SCANNER, "scan", ".",
                 "--baseline", "baseline.json"],
                cwd=root, capture_output=True, text=True)
            self.assertEqual(nested.returncode, 2)
            self.assertIn("SEC-BASELINE", nested.stdout)
            self.assertNotIn("Traceback", nested.stderr)

            write(root, "tools.mjs",
                  "const made = new Function ('return 1');\n")
            spaced = se.scan(root, today=TODAY)
            sinks = [(f["path"], f["line"])
                     for f in spaced["findings"]
                     if f["rule"] == "SEC-EVAL-EXEC"]
            self.assertEqual(sinks, [("tools.mjs", 1)])

    def test_missing_blob_among_many_refuses_fast_and_clean(self):
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            self.git(root, "add", "app.py")
            self.git(root, "commit", "-q", "-m", "fixture")
            oids = ["0" * 39 + "1"] + [
                "%040x" % number for number in range(2, 5002)]
            before = len(se.threading.enumerate())
            started = time.monotonic()
            with self.assertRaises(ValueError):
                se._read_blobs(root, oids)
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 5)
            self.assertEqual(len(se.threading.enumerate()), before)

    def test_non_ascii_tracked_name_under_ascii_locale(self):
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "café-leak.py", "TOKEN = '" + fake + "'\n")
            self.git(root, "add", "café-leak.py")
            env = dict(os.environ)
            env.update({"LC_ALL": "C", "LANG": "C",
                        "PYTHONCOERCECLOCALE": "0",
                        "PYTHONUTF8": "0"})
            cli = subprocess.run(
                [sys.executable, SCANNER, "scan", root,
                 "--tracked-only"],
                capture_output=True, env=env)
            self.assertEqual(cli.returncode, 2)
            self.assertIn("café-leak.py",
                          cli.stdout.decode("utf-8"))
            self.assertNotIn(b"Traceback", cli.stderr)

    def test_binary_gap_lock_text_and_empty_expected_head(self):
        fake = "ghp_" + "A1b2C3d4" * 4
        secret = "TOKEN = '" + fake + "'\n"
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "lock")
            os.makedirs(root)
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, "leak.lock", secret)
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            locked = se.scan(root, expect_head=head, today=TODAY,
                             tracked_only=True)
            self.assertEqual(locked["exit_code"], 2)
            self.assertIn("leak.lock",
                          [f["path"] for f in locked["findings"]])

            root = os.path.join(td, "binary")
            os.makedirs(root)
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, "leak.bin", secret)
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            binary = se.scan(root, expect_head=head, today=TODAY,
                             tracked_only=True)
            self.assertEqual(binary["exit_code"], 1)
            self.assertEqual(binary["scope"]["skipped_binary"], 1)
            self.assertIn("binary file not scanned: leak.bin",
                          binary["coverage_gaps"])
            whole = se.scan(root, today=TODAY)
            self.assertIn("binary file not scanned: leak.bin",
                          whole["coverage_gaps"])

            # A supplied empty expected head refuses. It never
            # downgrades an exact commit scan to the cleaned index.
            self.git(root, "rm", "-q", "--cached", "leak.bin")
            empty = se.scan(root, expect_head="", today=TODAY,
                            tracked_only=True)
            self.assertEqual(empty["verdict"], "do not ship")
            self.assertEqual(empty["exit_code"], 3)
            self.assertIsNone(empty["tracked_source"])
            cli = subprocess.run(
                [sys.executable, SCANNER, "scan", root,
                 "--tracked-only", "--expect-head", ""],
                capture_output=True, text=True)
            self.assertEqual(cli.returncode, 3)
            self.assertNotIn("stage zero index", cli.stdout)

    def test_whole_tree_empty_head_and_directory_gaps(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "app.py", "VALUE = 1\n")
            empty = se.scan(root, expect_head="", today=TODAY)
            self.assertEqual(empty["verdict"], "do not ship")
            self.assertEqual(empty["exit_code"], 3)
            self.assertIn("expected head",
                          " ".join(empty["warnings"]))

            outside = os.path.join(root, "outside")
            os.makedirs(outside)
            write(outside, "leak.py", "VALUE = 2\n")
            os.symlink(outside, os.path.join(root, "linked"))
            linked = se.scan(root, today=TODAY)
            self.assertEqual(linked["exit_code"], 1)
            self.assertEqual(linked["scope"]["skipped_symlink"], 1)
            self.assertIn("symlink not followed: linked",
                          linked["coverage_gaps"])

            locked = os.path.join(root, "locked")
            os.makedirs(locked)
            real_walk = os.walk

            def failing_walk(path, onerror=None):
                if onerror is not None:
                    onerror(PermissionError(
                        13, "Permission denied", locked))
                yield root, [], ["app.py"]

            with mock.patch.object(se.os, "walk", failing_walk):
                unreadable = se.scan(root, today=TODAY)
            self.assertEqual(unreadable["exit_code"], 1)
            self.assertIn(
                "unreadable directory not scanned: locked",
                " ".join(unreadable["coverage_gaps"]))
            self.assertIs(os.walk, real_walk)

    def test_symlink_physical_scope_and_corrupt_head(self):
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "repo")
            os.makedirs(os.path.join(root, "pkg"))
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, "pkg/app.py", "VALUE = 2\n")
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "fixture")
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            tree = subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD^{tree}"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            self.git(root, "tag", "-a", "fixture-tag", "-m", "tag")
            tag = subprocess.run(
                ["git", "-C", root, "rev-parse", "fixture-tag"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            for wrong in (tree, tag):
                refused = se.scan(root, expect_head=wrong,
                                  today=TODAY, tracked_only=True)
                self.assertEqual(refused["exit_code"], 3)
                self.assertIsNone(refused["dirty"])
                # Head itself pointing at a tree or annotated tag
                # refuses in both modes, even when the same value
                # is named as the expected head. Neither object is
                # a commit the scan can bind to.
                with open(os.path.join(root, ".git", "HEAD"), "w",
                          encoding="utf-8") as handle:
                    handle.write(wrong + "\n")
                for expect in (wrong, None):
                    corrupt_kind = se.scan(
                        root, expect_head=expect, today=TODAY,
                        tracked_only=True)
                    self.assertEqual(corrupt_kind["verdict"],
                                     "do not ship")
                    self.assertEqual(corrupt_kind["exit_code"], 3)
                    self.assertIsNone(corrupt_kind["dirty"])
                with open(os.path.join(root, ".git", "HEAD"), "w",
                          encoding="utf-8") as handle:
                    handle.write(head + "\n")

            root_link = os.path.join(td, "root-link")
            os.symlink(root, root_link)
            via_link = se.scan(root_link, expect_head=head,
                               today=TODAY, tracked_only=True)
            self.assertEqual(via_link["verdict"], "ship")
            self.assertEqual(via_link["tracked_scope"],
                             "repository_root")
            self.assertEqual(via_link["scope"]["files_seen"], 2)

            pkg_link = os.path.join(td, "pkg-link")
            os.symlink(os.path.join(root, "pkg"), pkg_link)
            implicit = se.scan(pkg_link, today=TODAY,
                               tracked_only=True)
            self.assertEqual(implicit["exit_code"], 3)
            explicit = se.scan(pkg_link, expect_head=head,
                               today=TODAY, tracked_only=True,
                               tracked_subfolder=True)
            self.assertEqual(explicit["verdict"], "ship")
            self.assertEqual(explicit["tracked_scope"], "subfolder")
            self.assertEqual(explicit["scope"]["files_seen"], 1)

            # A symbolic link followed by a parent step names the
            # physical repository, not the lexical one. The link
            # inside the clean repository points into the secret
            # repository package, so link then parent is the
            # secret repository root and the command line must
            # scan that repository and block on its secret.
            secret_root = os.path.join(td, "secret-repo")
            os.makedirs(os.path.join(secret_root, "pkg"))
            self.git(secret_root, "init", "-q")
            fake = "ghp_" + "A1b2C3d4" * 4
            write(secret_root, "leak.py",
                  "TOKEN = '" + fake + "'\n")
            write(secret_root, "pkg/app.py", "VALUE = 3\n")
            self.git(secret_root, "add", ".")
            self.git(secret_root, "commit", "-q", "-m", "fixture")
            secret_head = subprocess.run(
                ["git", "-C", secret_root, "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True
            ).stdout.strip()
            os.symlink(os.path.join(secret_root, "pkg"),
                       os.path.join(root, "link"))
            via_parent = subprocess.run(
                [sys.executable, SCANNER, "scan",
                 os.path.join(root, "link", ".."),
                 "--tracked-only", "--expect-head", secret_head,
                 "--format", "json"],
                capture_output=True, text=True)
            self.assertEqual(via_parent.returncode, 2,
                             via_parent.stdout + via_parent.stderr)
            self.assertEqual(
                json.loads(via_parent.stdout)["head"], secret_head)

            with open(os.path.join(root, ".git", "HEAD"), "w",
                      encoding="utf-8") as handle:
                handle.write("1" * 40 + "\n")
            corrupt = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(corrupt["verdict"], "do not ship")
            self.assertEqual(corrupt["exit_code"], 3)

    def test_empty_repository_and_linked_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "repo")
            os.makedirs(os.path.join(root, "pkg"))
            self.git(root, "init", "-q")
            empty = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(empty["exit_code"], 1)
            self.assertIn("no head yet", " ".join(empty["warnings"]))
            self.assertIn("zero tracked files",
                          " ".join(empty["warnings"]))

            write(root, "pkg/app.py", "VALUE = 1\n")
            self.git(root, "add", "pkg/app.py")
            staged = se.scan(root, today=TODAY, tracked_only=True)
            self.assertTrue(staged["dirty"])
            self.assertIn("no head yet",
                          " ".join(staged["warnings"]))
            self.git(root, "commit", "-q", "-m", "fixture")

            linked = os.path.join(td, "linked")
            self.git(root, "worktree", "add", "-q", linked)
            linked_root = se.scan(linked, today=TODAY,
                                  tracked_only=True)
            self.assertEqual(linked_root["verdict"], "ship")
            self.assertEqual(linked_root["tracked_scope"],
                             "repository_root")
            implicit = se.scan(os.path.join(linked, "pkg"),
                               today=TODAY, tracked_only=True)
            self.assertEqual(implicit["exit_code"], 3)
            self.assertIsNone(implicit["dirty"])
            explicit = se.scan(os.path.join(linked, "pkg"),
                               today=TODAY, tracked_only=True,
                               tracked_subfolder=True)
            self.assertEqual(explicit["verdict"], "ship")
            self.assertEqual(explicit["tracked_scope"], "subfolder")
            write(linked, "pkg/app.py", "VALUE = 2\n")
            changed = se.scan(linked, today=TODAY, tracked_only=True)
            self.assertTrue(changed["dirty"])

    def test_dirty_state_failure_refuses_tracked_scan(self):
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            self.git(root, "add", "app.py")
            self.git(root, "commit", "-q", "-m", "clean fixture")
            real_run_git = se._run_git

            def fail_status(scan_root, args, timeout=60):
                if args and args[0] == "status":
                    return subprocess.CompletedProcess(
                        args, 128, stdout=b"", stderr=b"failed")
                return real_run_git(scan_root, args, timeout=timeout)

            with mock.patch.object(se, "_run_git",
                                   side_effect=fail_status):
                result = se.scan(root, today=TODAY,
                                 tracked_only=True)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 3)
            self.assertIsNone(result["dirty"])
            self.assertIn("could not determine the dirty state",
                          " ".join(result["warnings"]))
            self.assertIn("dirty state unknown",
                          se.render_text(result))

    def test_proven_scope_baseline_paths_and_trailing_space(self):
        fake = "ghp_" + "A1b2C3d4" * 4
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "repo ")
            os.makedirs(os.path.join(root, "pkg"))
            self.git(root, "init", "-q")
            write(root, "app.py", "VALUE = 1\n")
            write(root, "pkg/leak.py", "TOKEN = '" + fake + "'\n")
            self.git(root, "add", "app.py", "pkg/leak.py")
            self.git(root, "commit", "-q", "-m", "fixture")

            explicit_root = se.scan(
                root, today=TODAY, tracked_only=True,
                tracked_subfolder=True)
            self.assertEqual(explicit_root["tracked_scope"],
                             "repository_root")
            self.assertEqual(explicit_root["scope"]["files_seen"], 2)
            self.assertEqual(
                {finding["path"]
                 for finding in explicit_root["findings"]},
                {"pkg/leak.py"})
            entries = [
                {"rule": finding["rule"],
                 "path": finding["path"],
                 "fingerprint": finding["fingerprint"],
                 "reason": "fixture secret, reviewed by hand",
                 "expiry": "2027-01-31",
                 "reviewer": "second pair"}
                for finding in explicit_root["findings"]]
            baseline = write(
                td, "baseline.json",
                json.dumps({"entries": entries}))
            subfolder = se.scan(
                os.path.join(root, "pkg"), baseline,
                today=TODAY, tracked_only=True,
                tracked_subfolder=True)
            self.assertEqual(subfolder["tracked_scope"], "subfolder")
            self.assertEqual(subfolder["findings"], [])
            self.assertEqual(len(subfolder["baselined"]),
                             len(entries))

    def test_tracked_only_outside_git_checkout_fails_closed(self):
        # The shared helper chooses a parent outside every git
        # checkout, so this case proves the outside checkout
        # refusal rather than depending on the runner temporary
        # folder location. The implicit subfolder case above
        # covers the inside-checkout shape either way.
        parent = self.outside_checkout_parent()
        with tempfile.TemporaryDirectory(dir=parent) as root:
            write(root, "app.py", "VALUE = 1\n")
            result = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 3)
            self.assertEqual(result["scope"]["files_scanned"], 0)
            self.assertIsNone(result["dirty"])
            self.assertIn("tracked-only scan refused",
                          result["warnings"][0])

    def test_medium_finding_warns_not_blocks(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "client.py",
                  "requests.get(url, " + "verify" + "=False)\n")
            result = se.scan(root, today=TODAY)
            self.assertEqual(result["by_severity"]["medium"], 1)
            self.assertEqual(result["verdict"],
                             "ship with named warnings")
            self.assertEqual(result["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
