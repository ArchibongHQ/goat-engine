#!/usr/bin/env python3
"""Tests for the exact suite wrapper, fake runners only.

Every runner here is a small synthetic script written into a temporary
directory. No real suite runs and no pipeline job is touched.
"""
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
WRAPPER = REPO / "scripts" / "run-exact-suite.sh"
BASH = shutil.which("bash") or (
    r"C:\Program Files\Git\bin\bash.exe"
    if Path(r"C:\Program Files\Git\bin\bash.exe").exists() else None)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.checkout = root / "checkout"
        self.checkout.mkdir()
        git(self.checkout, "init", "-q")
        git(self.checkout, "config", "user.email", "synthetic@example.test")
        git(self.checkout, "config", "user.name", "Synthetic Test")
        (self.checkout / "README.md").write_text("synthetic\n",
                                                 encoding="utf-8")
        git(self.checkout, "add", "README.md")
        git(self.checkout, "commit", "-q", "-m", "synthetic")
        self.head = subprocess.run(
            ["git", "-C", str(self.checkout), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True).stdout.strip()
        self.log = root / "suite.log"
        self.heartbeat = root / "heartbeat.txt"
        self.status = root / "status.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def fake_runner(self, body, name="fake_runner.sh"):
        path = Path(self.tmp.name) / name
        path.write_text("#!/usr/bin/env bash\n" + body + "\n",
                        encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP
                   | stat.S_IXOTH)
        return path

    def run_wrapper(self, runner, expected_head=None, workers="2",
                    load_ceiling="8", checkout=None, extra_env=None):
        args = [
            BASH, str(WRAPPER),
            "--checkout", str(checkout or self.checkout),
            "--log", str(self.log),
            "--heartbeat", str(self.heartbeat),
            "--status", str(self.status),
            "--expected-head", expected_head or self.head,
            "--workers", str(workers),
            "--load-ceiling", str(load_ceiling),
            "--runner", str(runner),
        ]
        env = dict(os.environ)
        env["GOAT_WRAPPER_HEARTBEAT_SECONDS"] = "0.05"
        if extra_env:
            env.update(extra_env)
        return subprocess.run(args, capture_output=True, text=True,
                              env=env, timeout=30)

    def read_status(self):
        fields = {}
        for line in self.status.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                fields[key] = value
        return fields

    def test_runner_exit_one_gives_wrapper_exit_one(self):
        runner = self.fake_runner("echo failing; exit 1")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 1)
        fields = self.read_status()
        self.assertEqual(fields["runner_exit"], "1")
        self.assertEqual(fields["wrapper_exit"], "1")
        self.assertIn("failing", self.log.read_text(encoding="utf-8"))

    def test_runner_exit_zero_gives_wrapper_exit_zero(self):
        runner = self.fake_runner("echo ok")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0)
        fields = self.read_status()
        self.assertEqual(fields["runner_exit"], "0")
        self.assertEqual(fields["wrapper_exit"], "0")

    def test_runner_exit_two_gives_wrapper_exit_two(self):
        runner = self.fake_runner("exit 2")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(self.read_status()["runner_exit"], "2")

    def test_signalled_runner_never_exits_zero(self):
        runner = self.fake_runner("kill -TERM $$")
        proc = self.run_wrapper(runner)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.returncode, 143)
        self.assertEqual(self.read_status()["runner_exit"], "143")
        self.assertIn("signal", self.read_status()["reason"])

    def test_missing_checkout_exits_125_with_reason(self):
        runner = self.fake_runner("exit 0")
        proc = self.run_wrapper(runner,
                                checkout=Path(self.tmp.name) / "absent")
        self.assertEqual(proc.returncode, 125)
        fields = self.read_status()
        self.assertEqual(fields["wrapper_exit"], "125")
        self.assertIn("does not exist", fields["reason"])

    def test_head_mismatch_exits_125_with_reason(self):
        runner = self.fake_runner("exit 0")
        proc = self.run_wrapper(runner, expected_head="0" * 40)
        self.assertEqual(proc.returncode, 125)
        self.assertIn("does not match expected head",
                      self.read_status()["reason"])

    def test_status_fields_bound_and_nigerian_times(self):
        runner = self.fake_runner("echo ok")
        proc = self.run_wrapper(runner, workers="4", load_ceiling="5.5")
        self.assertEqual(proc.returncode, 0)
        fields = self.read_status()
        for name in ("checkout", "log", "heartbeat", "status",
                     "expected_head", "head", "workers", "load_ceiling",
                     "load", "started_at", "ended_at", "runner_exit",
                     "wrapper_exit"):
            self.assertIn(name, fields)
        self.assertEqual(fields["workers"], "4")
        self.assertEqual(fields["load_ceiling"], "5.5")
        self.assertEqual(fields["head"], self.head)
        self.assertEqual(fields["expected_head"], self.head)
        self.assertTrue(fields["started_at"].endswith("+01:00"))
        self.assertTrue(fields["ended_at"].endswith("+01:00"))

    def test_runner_receives_bound_environment_in_checkout(self):
        runner = self.fake_runner(
            'printf "%s|%s|%s|%s\\n" "$GOAT_SUITE_JOBS" '
            '"$GOAT_EXPECTED_HEAD" "$GOAT_SUITE_LOAD_CEILING" '
            '"$(pwd -W)" > runner_env.txt')
        proc = self.run_wrapper(runner, workers="3", load_ceiling="7.25")
        self.assertEqual(proc.returncode, 0)
        text = (self.checkout / "runner_env.txt").read_text(
            encoding="utf-8").strip()
        jobs, expected, ceiling, cwd = text.split("|", 3)
        self.assertEqual(jobs, "3")
        self.assertEqual(expected, self.head)
        self.assertEqual(ceiling, "7.25")
        self.assertEqual(Path(cwd).resolve(), self.checkout.resolve())

    def test_heartbeat_written_while_runner_runs(self):
        runner = self.fake_runner("sleep 5")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0)
        lines = [x for x in self.heartbeat.read_text(
            encoding="utf-8").splitlines() if x.strip()]
        self.assertGreaterEqual(len(lines), 2)
        self.assertTrue(all(x.endswith("+01:00") for x in lines))

    def test_no_unconditional_exit_zero_line_by_name(self):
        text = WRAPPER.read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            self.assertFalse(stripped.startswith("exit 0"),
                             "unconditional exit 0 line found: %r" % line)
        self.assertIn('exit "$wrapper_exit"', text)


if __name__ == "__main__":
    unittest.main()
