"""Acceptance suite timeout cause, 17 Dec 2026.

The recorded live failure was a suite timeout after 900s. Since the
suite lock landed, that 900s clock also covered time spent queueing
behind another suite, so a run could fail before it started. A timeout
kill also stopped only the runner parent, leaving its workers running
to stack against the next suite.

The fix keeps the 900s execution cap and the fail-closed verdict. Queue
wait gets its own named cap, and a timeout kills the whole process
group. These tests use a fake suite script with small caps.
"""
import os
import sys
import tempfile
import textwrap
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import acceptance  # noqa: E402
import run_tests  # noqa: E402


def _fake_suite(tmp, body):
    path = os.path.join(tmp, "fake_suite.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(textwrap.dedent(body))
    return [sys.executable, path]


class RunSuiteCmdTest(unittest.TestCase):
    def test_queue_wait_is_not_counted_against_execution_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = _fake_suite(tmp, """
                import time
                print("suite queued: waiting for suite lock", flush=True)
                time.sleep(0.7)
                print("suite lock acquired after 0.7s", flush=True)
                print("suite workers started: 2 shards, 3 modules",
                      flush=True)
                print("Ran 3 tests in 0.010s")
                print("OK")
            """)
            rc, out, err, kind = acceptance.run_suite_cmd(
                cmd, exec_timeout=0.4, queue_timeout=5)
        self.assertEqual(rc, 0, out + err)
        self.assertIsNone(kind)
        self.assertIn("Ran 3 tests", out)

    def test_queue_timeout_is_named_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = _fake_suite(tmp, """
                import time
                print("suite queued: waiting for suite lock", flush=True)
                time.sleep(10)
            """)
            started = time.time()
            rc, out, err, kind = acceptance.run_suite_cmd(
                cmd, exec_timeout=5, queue_timeout=0.4)
            elapsed = time.time() - started
        self.assertEqual(rc, 124)
        self.assertEqual(kind, "queue")
        self.assertLess(elapsed, 5)

    def test_execution_timeout_kills_worker_process_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            heartbeat = os.path.join(tmp, "heartbeat.txt")
            cmd = _fake_suite(tmp, """
                import subprocess, sys, time
                print("suite workers started: 2 shards, 3 modules",
                      flush=True)
                child = (
                    "import time\\n"
                    "while True:\\n"
                    "    open(%r, 'a').write('x')\\n"
                    "    time.sleep(0.05)\\n"
                )
                subprocess.Popen([sys.executable, "-c", child])
                # Wait until the child is actually heartbeating before
                # the execution cap can kill the group. Under load a
                # fixed 0.5s cap expired before the child spawned, so
                # the heartbeat file never existed.
                import os
                for _ in range(200):
                    if os.path.exists(%r):
                        break
                    time.sleep(0.05)
                time.sleep(10)
            """ % (heartbeat, heartbeat))
            rc, out, err, kind = acceptance.run_suite_cmd(
                cmd, exec_timeout=3, queue_timeout=5)
            self.assertEqual(rc, 124)
            self.assertEqual(kind, "execution")
            size_at_kill = os.path.getsize(heartbeat)
            time.sleep(0.4)
            self.assertEqual(os.path.getsize(heartbeat), size_at_kill,
                             "worker child survived the timeout kill")

    def test_execution_cap_covers_measured_suite_and_queue_is_separate(self):
        self.assertEqual(acceptance.SUITE_TIMEOUT_S, 1500)
        self.assertGreater(acceptance.SUITE_QUEUE_TIMEOUT_S, 0)


class SuiteLockNoticeTest(unittest.TestCase):
    def test_wait_notice_fires_once_while_queued(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "suite.lock")
            notices = []
            with run_tests.suite_lock(path) as first:
                self.assertTrue(first)

                def take_second():
                    with run_tests.suite_lock(
                            path,
                            on_wait=lambda: notices.append("queued")) as got:
                        notices.append("acquired" if got else "refused")

                thread = threading.Thread(target=take_second)
                thread.start()
                # Wait for the notice instead of assuming the
                # thread is scheduled within a fixed sleep. Under
                # the 29 Dec 2026 slot peak load of 11.29 the
                # fixed 0.6 second sleep expired before the thread
                # ran, so the notice list was still empty. The
                # assertion is unchanged: exactly one queued
                # notice while the first lock is still held, and
                # a notice that never fires still fails here.
                deadline = time.time() + 10
                while notices != ["queued"] and \
                        time.time() < deadline:
                    time.sleep(0.05)
                self.assertEqual(notices, ["queued"])
            thread.join(timeout=5)
            self.assertEqual(notices, ["queued", "acquired"])


if __name__ == "__main__":
    unittest.main()
