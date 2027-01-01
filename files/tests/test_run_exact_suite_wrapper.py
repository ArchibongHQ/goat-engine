#!/usr/bin/env python3
"""Tests for the exact suite wrapper, fake runners only.

Every runner here is a small synthetic script written into a temporary
directory. No real suite runs and no pipeline job is touched.
"""
import os
import signal
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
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


def make_link(target, link):
    """Create a symlink, or a hard link where symlink privilege is absent.

    Windows without symlink privilege refuses os.symlink with WinError
    1314. A hard link exercises the same truncate-through-link path in
    the old wrapper and is available to an ordinary Windows user.
    """
    try:
        os.symlink(target, link)
        return "symlink"
    except (OSError, NotImplementedError):
        os.link(target, link)
        return "hardlink"


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.checkout = self.root / "checkout"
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
        self.log = self.root / "suite.log"
        self.heartbeat = self.root / "heartbeat.txt"
        self.status = self.root / "status.txt"
        # Tests run the wrapper with a low recorded load so the load
        # ceiling is enforced identically on Linux and Windows. The
        # production wrapper reads /proc/loadavg and fails closed if it
        # cannot read a load value while a ceiling is bound.
        self.load_file = self.root / "load.txt"
        self.load_file.write_text("0.50\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def fake_runner(self, body, name="fake_runner.sh"):
        path = Path(self.tmp.name) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/usr/bin/env bash\n" + body + "\n",
                        encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP
                   | stat.S_IXOTH)
        return path

    def wrapper_args(self, runner, expected_head=None, workers="2",
                     load_ceiling="8", checkout=None):
        return [
            BASH, str(WRAPPER),
            "--checkout", str(checkout or self.checkout),
            "--log", str(self.log),
            "--heartbeat", str(self.heartbeat),
            "--status", str(self.status),
            "--expected-head", expected_head or self.head,
            "--workers", str(workers),
            "--load-ceiling", str(load_ceiling),
            "--test-mode", "--runner", str(runner),
        ]

    def default_wrapper_args(self, expected_head=None, workers="2",
                             load_ceiling="8", checkout=None):
        return [
            BASH, str(WRAPPER),
            "--checkout", str(checkout or self.checkout),
            "--log", str(self.log),
            "--heartbeat", str(self.heartbeat),
            "--status", str(self.status),
            "--expected-head", expected_head or self.head,
            "--workers", str(workers),
            "--load-ceiling", str(load_ceiling),
        ]

    def wrapper_env(self, extra_env=None):
        env = dict(os.environ)
        env["GOAT_WRAPPER_HEARTBEAT_SECONDS"] = "0.05"
        env["GOAT_WRAPPER_LOAD_FILE"] = str(self.load_file)
        if extra_env:
            env.update(extra_env)
        return env

    def run_wrapper(self, runner, expected_head=None, workers="2",
                    load_ceiling="8", checkout=None, extra_env=None):
        args = self.wrapper_args(runner, expected_head=expected_head,
                                 workers=workers, load_ceiling=load_ceiling,
                                 checkout=checkout)
        return subprocess.run(args, capture_output=True, text=True,
                              env=self.wrapper_env(extra_env), timeout=30)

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
        proc = self.run_wrapper(runner, workers="2", load_ceiling="5.5")
        self.assertEqual(proc.returncode, 0)
        fields = self.read_status()
        for name in ("checkout", "log", "heartbeat", "status",
                     "expected_head", "head", "workers", "load_ceiling",
                     "load", "started_at", "ended_at", "runner_exit",
                     "wrapper_exit"):
            self.assertIn(name, fields)
        self.assertEqual(fields["workers"], "2")
        self.assertEqual(fields["load_ceiling"], "5.5")
        self.assertEqual(fields["head"], self.head)
        self.assertEqual(fields["expected_head"], self.head)
        self.assertTrue(fields["started_at"].endswith("+01:00"))
        self.assertTrue(fields["ended_at"].endswith("+01:00"))

    def test_default_runner_path_runs_without_override(self):
        target = self.checkout / "files" / "tests" / "run_tests.py"
        target.parent.mkdir(parents=True)
        target.write_text(
            "from pathlib import Path\n"
            "print('default runner ok')\n"
            "Path('default_ran.txt').write_text('yes', encoding='utf-8')\n",
            encoding="utf-8")
        git(self.checkout, "add", "files/tests/run_tests.py")
        git(self.checkout, "commit", "-q", "-m", "runner")
        self.head = subprocess.run(
            ["git", "-C", str(self.checkout), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True).stdout.strip()
        # Test-change-reason: this test proves the default runner
        # path, not the load source. Keep the injected low load
        # file every other wrapper test uses; reading the real
        # machine load made the test fail whenever the canonical
        # suite itself pushed load past the ceiling (1 Jan 2027).
        # Load ceiling enforcement is pinned by its own tests.
        env = self.wrapper_env()
        env.pop("GOAT_WRAPPER_HEARTBEAT_SECONDS", None)
        proc = subprocess.run(
            self.default_wrapper_args(load_ceiling="8")
            + ["--test-mode"],
            capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((self.checkout / "default_ran.txt").exists())
        self.assertIn("default runner ok",
                      self.log.read_text(encoding="utf-8"))
        fields = self.read_status()
        self.assertEqual(fields["runner_exit"], "0")
        self.assertEqual(fields["wrapper_exit"], "0")
        # The injected load is test-only and the status says so;
        # a production canonical run records test_mode 0.
        self.assertEqual(fields["test_mode"], "1")
        self.assertEqual(fields["runner_kind"], "default")

    def test_nigerian_times_ignore_non_nigerian_host_timezone(self):
        runner = self.fake_runner("echo ok")
        before = datetime.now(timezone.utc).replace(microsecond=0)
        proc = self.run_wrapper(
            runner, extra_env={"TZ": "Pacific/Honolulu"})
        after = datetime.now(timezone.utc) + timedelta(seconds=1)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        fields = self.read_status()
        stamps = [fields["started_at"], fields["ended_at"]]
        stamps += [line for line in self.heartbeat.read_text(
            encoding="utf-8").splitlines() if line.strip()]
        for text in stamps:
            stamp = datetime.fromisoformat(text)
            self.assertEqual(stamp.utcoffset(), timedelta(hours=1))
            self.assertTrue(
                before - timedelta(seconds=1)
                <= stamp.astimezone(timezone.utc)
                <= after + timedelta(seconds=1),
                "stamp %s is not WAT for the known instant" % text)

    def test_runner_receives_bound_environment_in_checkout(self):
        # pwd -W is a Git Bash/MSYS flag; fall back to portable pwd so
        # the same test proves the working directory on Linux too.
        runner = self.fake_runner(
            'printf "%s|%s|%s|%s\\n" "$GOAT_SUITE_JOBS" '
            '"$GOAT_EXPECTED_HEAD" "$GOAT_SUITE_LOAD_CEILING" '
            '"$(pwd -W 2>/dev/null || pwd)" > runner_env.txt')
        proc = self.run_wrapper(runner, workers="2", load_ceiling="7.25")
        self.assertEqual(proc.returncode, 0)
        text = (self.checkout / "runner_env.txt").read_text(
            encoding="utf-8").strip()
        jobs, expected, ceiling, cwd = text.split("|", 3)
        self.assertEqual(jobs, "2")
        self.assertEqual(expected, self.head)
        self.assertEqual(ceiling, "7.25")
        self.assertEqual(Path(cwd).resolve(), self.checkout.resolve())

    def test_runner_path_with_spaces_is_not_word_split(self):
        runner = self.fake_runner("echo spaced > ran.txt",
                                  name="runner dir/fake runner.sh")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.checkout / "ran.txt").read_text(
            encoding="utf-8").strip(), "spaced")
        text = WRAPPER.read_text(encoding="utf-8")
        self.assertIn('exec "${runner_launch[@]}" "${runner_cmd[@]}"', text)
        self.assertNotIn("exec $runner", text)

    def test_heartbeat_written_while_runner_runs(self):
        runner = self.fake_runner("sleep 5")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0)
        lines = [x for x in self.heartbeat.read_text(
            encoding="utf-8").splitlines() if x.strip()]
        self.assertGreaterEqual(len(lines), 2)
        self.assertTrue(all(x.endswith("+01:00") for x in lines))

    def test_load_ceiling_above_limit_refuses_before_runner(self):
        self.load_file.write_text("9.50\n", encoding="utf-8")
        runner = self.fake_runner("touch ran.txt; exit 0")
        proc = self.run_wrapper(runner, load_ceiling="8")
        self.assertEqual(proc.returncode, 125)
        self.assertEqual(self.read_status()["wrapper_exit"], "125")
        self.assertIn("above ceiling", self.read_status()["reason"])
        self.assertFalse((self.checkout / "ran.txt").exists())

    def test_unreadable_load_refuses_when_ceiling_bound(self):
        runner = self.fake_runner("touch ran.txt; exit 0")
        proc = self.run_wrapper(
            runner, load_ceiling="8",
            extra_env={"GOAT_WRAPPER_LOAD_FILE":
                       str(self.root / "absent_load")})
        self.assertEqual(proc.returncode, 125)
        self.assertIn("not readable", self.read_status()["reason"])
        self.assertFalse((self.checkout / "ran.txt").exists())

    def test_heartbeat_interval_zero_is_refused(self):
        for value in ("0", "0.0", "0.000"):
            with self.subTest(value=value):
                runner = self.fake_runner("touch ran.txt; exit 0")
                proc = self.run_wrapper(
                    runner, extra_env={"GOAT_WRAPPER_HEARTBEAT_SECONDS":
                                       value})
                self.assertEqual(proc.returncode, 125)
                self.assertIn("greater than zero",
                              self.read_status()["reason"])
                self.assertFalse((self.checkout / "ran.txt").exists())

    def test_workers_above_suite_cap_are_refused(self):
        for value in ("3", "4", "8"):
            with self.subTest(value=value):
                runner = self.fake_runner("touch ran.txt; exit 0")
                proc = self.run_wrapper(runner, workers=value)
                self.assertEqual(proc.returncode, 125)
                self.assertIn("workers must be 1 or 2",
                              self.read_status()["reason"])
                self.assertFalse((self.checkout / "ran.txt").exists())

    def test_log_link_is_replaced_not_followed(self):
        victim = self.root / "victim.txt"
        victim.write_text("keep\n", encoding="utf-8")
        make_link(victim, self.log)
        runner = self.fake_runner("echo ok")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep\n")
        self.assertIn("ok", self.log.read_text(encoding="utf-8"))
        self.assertFalse(os.path.samefile(self.log, victim))

    def test_predictable_status_temp_is_not_used(self):
        text = WRAPPER.read_text(encoding="utf-8")
        self.assertIn("mktemp", text)
        self.assertNotIn(".tmp.$$", text)

    def test_status_temp_attack_links_are_not_followed(self):
        victim = self.root / "status_victim.txt"
        victim.write_text("keep\n", encoding="utf-8")
        runner = self.fake_runner("echo ok")
        pidfile = self.root / "wrapper.pid"
        script = (
            'pidfile="$1"; shift\n'
            'printf "%s\\n" "$$" > "$pidfile"\n'
            'sleep 0.5\n'
            'exec "$@"\n')
        args = [
            BASH, "-c", script, "_", str(pidfile),
            *self.wrapper_args(runner),
        ]
        proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                env=self.wrapper_env())
        deadline = time.time() + 10
        while not pidfile.exists() and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(pidfile.exists(), "wrapper pid was not recorded")
        pid = pidfile.read_text(encoding="utf-8").strip()
        attack = Path(str(self.status) + ".tmp." + pid)
        make_link(victim, attack)
        stdout, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stdout + stderr)
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep\n")
        self.assertEqual(self.read_status()["wrapper_exit"], "0")

    def test_no_unconditional_exit_zero_line_by_name(self):
        text = WRAPPER.read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            self.assertFalse(stripped.startswith("exit 0"),
                             "unconditional exit 0 line found: %r" % line)
        self.assertIn('exit "$wrapper_exit"', text)

    def test_wrapper_strips_inherited_shard(self):
        runner = self.fake_runner('printf "%s" "${GOAT_SUITE_SHARD-unset}" > shard.txt')
        proc = self.run_wrapper(runner, extra_env={"GOAT_SUITE_SHARD": "2"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.checkout / "shard.txt").read_text(), "unset")

    def test_wrapper_strips_inherited_lock_held(self):
        runner = self.fake_runner('printf "%s" "${GOAT_SUITE_LOCK_HELD-unset}" > lock.txt')
        proc = self.run_wrapper(runner, extra_env={"GOAT_SUITE_LOCK_HELD": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.checkout / "lock.txt").read_text(), "unset")

    def test_wrapper_refuses_dirty_checkout(self):
        for mode in ("modified", "untracked"):
            with self.subTest(mode=mode):
                if mode == "modified":
                    (self.checkout / "README.md").write_text("dirty\n")
                else:
                    (self.checkout / "untracked.txt").write_text("x\n")
                runner = self.fake_runner("touch ran.txt; exit 0")
                proc = self.run_wrapper(runner)
                self.assertEqual(proc.returncode, 125)
                self.assertIn("dirty_checkout", self.read_status()["reason"])
                self.assertFalse((self.checkout / "ran.txt").exists())
                git(self.checkout, "checkout", "--", "README.md")
                untracked = self.checkout / "untracked.txt"
                if untracked.exists():
                    untracked.unlink()

    def test_wrapper_refuses_long_window_load(self):
        self.load_file.write_text("0.50 9.50 0.50\n")
        runner = self.fake_runner("touch ran.txt; exit 0")
        proc = self.run_wrapper(runner, load_ceiling="8")
        self.assertEqual(proc.returncode, 125)
        self.assertIn("5 minute", self.read_status()["reason"])
        self.assertEqual(self.read_status()["load_5"], "9.50")
        self.assertFalse((self.checkout / "ran.txt").exists())
        self.load_file.write_text("8 8 8\n")
        proc = self.run_wrapper(self.fake_runner("exit 0"), load_ceiling="8")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_status_records_runner_override(self):
        runner = self.fake_runner("exit 0")
        proc = self.run_wrapper(runner)
        self.assertEqual(proc.returncode, 0)
        fields = self.read_status()
        self.assertEqual(fields["runner"], str(runner))
        self.assertEqual(fields["runner_kind"], "override")

    def test_status_records_default_runner(self):
        target = self.checkout / "files" / "tests" / "run_tests.py"
        target.parent.mkdir(parents=True)
        target.write_text("print('ok')\n")
        git(self.checkout, "add", "files/tests/run_tests.py")
        git(self.checkout, "commit", "-q", "-m", "runner")
        self.head = subprocess.run(["git", "-C", str(self.checkout), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        env = self.wrapper_env(); env.pop("GOAT_WRAPPER_LOAD_FILE", None); env.pop("GOAT_WRAPPER_HEARTBEAT_SECONDS", None)
        env.pop("GOAT_WRAPPER_HEARTBEAT_SECONDS", None)
        proc = subprocess.run(self.default_wrapper_args(load_ceiling="16"), capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        fields = self.read_status()
        self.assertEqual(fields["runner_kind"], "default")
        self.assertIn("files/tests/run_tests.py", fields["runner"])

    def test_load_file_refused_without_runner_override(self):
        proc = subprocess.run(self.default_wrapper_args(), capture_output=True, text=True, env=self.wrapper_env(), timeout=30)
        self.assertEqual(proc.returncode, 125)
        self.assertIn("GOAT_WRAPPER_LOAD_FILE", self.read_status()["reason"])

    @unittest.skipUnless(os.name == "posix", "process groups are POSIX")
    def test_stopped_wrapper_leaves_no_workers(self):
        runner = self.fake_runner('sleep 30 & echo $! > child.pid; wait')
        proc = subprocess.Popen(self.wrapper_args(runner), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.wrapper_env())
        pidfile = self.checkout / "child.pid"
        deadline = time.time() + 10
        while not pidfile.exists() and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(pidfile.exists())
        child_pid = int(pidfile.read_text().strip())
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=15)
        self.assertNotEqual(proc.returncode, 0)
        deadline = time.time() + 5
        alive = True
        while time.time() < deadline:
            try:
                os.kill(child_pid, 0)
            except OSError:
                alive = False; break
            time.sleep(0.05)
        self.assertFalse(alive, "runner child survived wrapper stop")

    def test_unwritable_final_status_fails_wrapper(self):
        runner = self.fake_runner('rm "$STATUS_FILE"; mkdir "$STATUS_FILE"; exit 0')
        try:
            proc = self.run_wrapper(runner, extra_env={"STATUS_FILE": str(self.status)})
        finally:
            if self.status.is_dir():
                self.status.rmdir()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("status write", proc.stderr)

    def test_wrapper_header_names_baseline_limit(self):
        text = WRAPPER.read_text(encoding="utf-8")
        self.assertIn("does not run the baseline gate", text)
        self.assertIn("never baseline proof", text)

    def test_output_inside_checkout_refused(self):
        runner=self.fake_runner("exit 0")
        args=self.wrapper_args(runner); args[args.index("--log")+1]=str(self.checkout/"README.md")
        proc=subprocess.run(args,capture_output=True,text=True,env=self.wrapper_env(),timeout=30)
        self.assertEqual(proc.returncode,125); self.assertIn("inside checkout",proc.stderr)
        self.assertEqual((self.checkout/"README.md").read_text(),"synthetic\n")
    def test_missing_arg_value_refused(self):
        proc=subprocess.run([BASH,str(WRAPPER),"--checkout"],capture_output=True,text=True,timeout=10)
        self.assertEqual(proc.returncode,125)
    def test_runner_requires_test_mode(self):
        runner=self.fake_runner("exit 0"); args=self.wrapper_args(runner); args.remove("--test-mode")
        proc=subprocess.run(args,capture_output=True,text=True,env=self.wrapper_env(),timeout=30)
        self.assertEqual(proc.returncode,125); self.assertIn("test-mode",self.read_status()["reason"])
    def test_status_has_run_id(self):
        proc=self.run_wrapper(self.fake_runner("exit 0")); self.assertEqual(proc.returncode,0)
        self.assertGreaterEqual(len(self.read_status()["run_id"]),16)
    def test_inherited_git_dir_stripped(self):
        runner=self.fake_runner('printf "%s" "${GIT_DIR-unset}" > gitdir.txt')
        proc=self.run_wrapper(runner,extra_env={"GIT_DIR":"/nonexistent/.git","PYTHONPATH":"/nonexistent"})
        self.assertEqual(proc.returncode,0,proc.stderr); self.assertEqual((self.checkout/"gitdir.txt").read_text(),"unset")

if __name__ == "__main__":
    unittest.main()
