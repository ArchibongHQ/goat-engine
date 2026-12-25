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
import tempfile
import unittest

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
    def test_clean_fixture_ships(self):
        with tempfile.TemporaryDirectory() as root:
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
            self.assertIn("Scope (tracked files only):",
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
            result = se.scan(loose, today=TODAY, tracked_only=True)
            self.assertEqual(result["scope"]["files_seen"], 0)
            self.assertEqual(result["verdict"],
                             "ship with named warnings")
            self.assertEqual(result["exit_code"], 1)
            self.assertIn("zero tracked files",
                          " ".join(result["warnings"]))

    def test_tracked_only_outside_git_checkout_fails_closed(self):
        # The suite runner points the temporary directory
        # inside this repository, so a plain temporary folder
        # is inside a git checkout and the tracked-only scan
        # lawfully finds the parent repository with zero
        # tracked files under it. That is the warning case
        # proven above, not the refusal case. Create the
        # folder under the system temporary directory, which
        # is outside every checkout, so the refusal is what
        # this test proves in every runner.
        outside = "/tmp" if os.path.isdir("/tmp") else None
        with tempfile.TemporaryDirectory(dir=outside) as root:
            write(root, "app.py", "VALUE = 1\n")
            result = se.scan(root, today=TODAY, tracked_only=True)
            self.assertEqual(result["verdict"], "do not ship")
            self.assertEqual(result["exit_code"], 3)
            self.assertEqual(result["scope"]["files_scanned"], 0)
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
