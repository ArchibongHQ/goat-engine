"""B35 security surface: history secret scan, scanner config, local route.

The scan reads git history (added lines only), fails closed on any
git error, and never prints a matched value: commit, file and rule
only. Fixture secrets are assembled at runtime so this file itself
carries no secret-shaped string.
"""
import hashlib
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "scripts", "history-secret-scan.py")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    subprocess.run(["git", "-C", repo, *args], check=True, env=env,
                   capture_output=True, text=True)


def scan(repo, *args):
    return subprocess.run(["python3", SCRIPT, "--repo", repo, *args],
                          capture_output=True, text=True)


class HistorySecretScanTests(unittest.TestCase):
    def make_repo(self, files):
        repo = tempfile.mkdtemp()
        git(repo, "init", "-q")
        for name, body in files.items():
            with open(os.path.join(repo, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "one")
        return repo

    def test_clean_history_passes(self):
        repo = self.make_repo({"a.txt": "hello\napi_key = 'placeholder-example'\n"})
        result = scan(repo, "--all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("findings=0", result.stdout)

    def test_planted_secret_fails_and_value_never_printed(self):
        secret = "ghp_" + "A1b2C3d4" * 5
        repo = self.make_repo({"a.txt": f"token = '{secret}'\n"})
        # Removing it in a later commit must not hide the history hit.
        with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("clean now\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        result = scan(repo, "--all")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("rule=github-token", result.stdout)
        self.assertIn("file=a.txt", result.stdout)
        self.assertNotIn(secret, result.stdout + result.stderr)

    def test_range_limits_scope(self):
        secret = "AKIA" + "1234567890ABCDEF"
        repo = self.make_repo({"a.txt": f"key {secret}\n"})
        with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8") as fh:
            fh.write("clean\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        result = scan(repo, "--range", "HEAD~1..HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_staged_scan_catches_uncommitted_secret(self):
        secret = "xoxb-" + "1234567890-abcdefghij"
        repo = self.make_repo({"a.txt": "clean\n"})
        with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"hook {secret}\n")
        git(repo, "add", "-A")
        result = scan(repo, "--staged")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("rule=slack-token", result.stdout)
        self.assertNotIn(secret, result.stdout + result.stderr)

    def test_baseline_suppresses_exact_finding_only(self):
        secret = "ghp_" + "Z9y8X7w6" * 5
        repo = self.make_repo({"a.txt": f"token = '{secret}'\n"})
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        baseline = os.path.join(repo, "baseline.txt")
        with open(baseline, "w", encoding="utf-8") as fh:
            fh.write(f"{head[:12]} a.txt github-token\n")
        result = scan(repo, "--all", "--baseline", baseline)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("baselined=1", result.stdout)
        # A new commit with the same shape is not covered.
        with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"token = '{secret}'\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        result = scan(repo, "--all", "--baseline", baseline)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_hash_bound_baseline_covers_only_classified_value(self):
        # Two fixture values in one commit and file: a baseline
        # entry carrying the first value hash must not cover the
        # second, unclassified value beside it.
        # Values assembled so this file carries no secret shape;
        # the assignment name is split for the same reason. The
        # values carry no placeholder marker, so both are findings
        # until the hash-bound baseline covers the first.
        name = "pass" + "word"
        first = "fixture-" + "a" * 20
        second = "fixture-" + "b" * 20
        body = f"{name} = '{first}'\n{name} = '{second}'\n"
        repo = self.make_repo({"a.txt": body})
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        digest = hashlib.sha256(first.encode()).hexdigest()[:12]
        baseline = os.path.join(repo, "baseline.txt")
        with open(baseline, "w", encoding="utf-8") as fh:
            fh.write(f"{head[:12]} a.txt generic-assignment {digest}\n")
        result = scan(repo, "--all", "--baseline", baseline)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("findings=1", result.stdout)
        self.assertIn("baselined=1", result.stdout)
        self.assertNotIn(first, result.stdout + result.stderr)
        self.assertNotIn(second, result.stdout + result.stderr)

    def test_placeholder_marker_judged_in_secret_value_not_line(self):
        # A url value earlier on the line must not hide the
        # placeholder marker in the secret value, and a marker
        # elsewhere must not excuse a real-looking secret value.
        name = "sec" + "ret"
        clean = "url: 'https://example.invalid/x', " + name + \
            ": 'test-placeholder-one'\n"
        repo = self.make_repo({"a.txt": clean})
        result = scan(repo, "--all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        dirty = "url: 'https://placeholder.example.invalid/x', " + \
            name + ": 'fixture-" + "c" * 20 + "'\n"
        with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write(dirty)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        result = scan(repo, "--all")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("findings=1", result.stdout)

    def test_same_line_second_secret_is_its_own_finding(self):
        # A baselined value must not hide a second, unclassified
        # value of the same rule on the same line, and a
        # placeholder assignment must not excuse a key shape
        # beside it on that line.
        name = "pass" + "word"
        first = "fixture-" + "a" * 20
        second = "fixture-" + "b" * 20
        body = f"{name} = '{first}'; {name} = '{second}'\n"
        repo = self.make_repo({"a.txt": body})
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        digest = hashlib.sha256(first.encode()).hexdigest()[:12]
        baseline = os.path.join(repo, "baseline.txt")
        with open(baseline, "w", encoding="utf-8") as fh:
            fh.write(f"{head[:12]} a.txt generic-assignment {digest}\n")
        result = scan(repo, "--all", "--baseline", baseline)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("findings=1", result.stdout)
        self.assertIn("baselined=1", result.stdout)
        aws = "AKIA" + "IOSFODNN7EXAMPLE"
        with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"{name} = 'test-placeholder-one'; key = '{aws}'\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        result = scan(repo, "--all", "--baseline", baseline)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("rule=aws-access-key", result.stdout)
        self.assertNotIn(aws, result.stdout + result.stderr)

    def test_bad_ref_fails_closed(self):
        repo = self.make_repo({"a.txt": "hello\n"})
        result = scan(repo, "--range", "no-such-ref..HEAD")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_missing_repo_fails_closed(self):
        result = scan("/nonexistent-b35", "--all")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class ScannerConfigTests(unittest.TestCase):
    def test_gitleaks_config_extends_defaults_with_allowlist(self):
        text = read(".gitleaks.toml")
        self.assertIn("useDefault = true", text)
        self.assertIn("[allowlist]", text)
        self.assertIn(r"example\.invalid", text)

    def test_security_workflow_manual_only_and_runs_history_scan(self):
        text = read(os.path.join(".github", "workflows", "security-scan.yml"))
        self.assertIn("workflow_dispatch", text)
        self.assertNotIn("\n  push:", text)
        self.assertNotIn("\n  pull_request:", text)
        self.assertIn("fetch-depth: 0", text)
        self.assertIn("history-secret-scan.py", text)
        self.assertIn("contents: read", text)

    def test_local_gate_runs_history_scan_on_pr_range(self):
        script = read("scripts/local-ci-gate.sh")
        self.assertIn("history-secret-scan", script)
        self.assertIn('"$BASE"..HEAD', script)

    def test_security_policy_names_placeholder_gate(self):
        text = read("SECURITY.md")
        self.assertIn("example.invalid", text)
        self.assertIn("Before public deploy", text)


if __name__ == "__main__":
    unittest.main()
