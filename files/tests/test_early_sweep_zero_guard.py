#!/usr/bin/env python3
"""Early sweep zero guard (23 Dec 2026): early_acquire.py treated a
rate-limit / malformed listing page as a genuine empty page.

Recorded that night (WAT): 21:59 and 22:00:29 early acquire logged
"page 1: 0 tournaments, 0 events (totalNum=None)", wrote an empty
early_events.json and exited DONE; the prep sweep at 22:01:39 on the
same endpoint got 64 events (55 kept for 24 Dec, 2 in the 00:00-06:00
early window), and a 22:14 early rerun got the same 64 and kept the
2 early fixtures (01:00 and 03:00 WAT). sweep.py has carried the
bizCode 19411 guard since F-255 (10 Dec); early_acquire.py never got
it, and it also accepted totalNum=None as a real zero.

These tests replay the recorded shapes through early_acquire.py as a
subprocess with a fake `curl` on PATH (no network): a 19411 page and
a totalNum-null page must retry into the 64-event page; a persistent
19411 must abort without overwriting early_events.json; a genuine
totalNum=0 page is accepted only when fixtures.json does not prove
early fixtures exist, and fails closed when it does. The early
window boundaries (00:00:00 and 05:59:59 WAT in, 23:59:59 the night
before and 06:00:00 WAT out) are replayed too.

The run-folder sync rewrites WORK, the window dates and the coverage
date in its copy of early_acquire.py; this test does the same string
replacements into a temp run folder and asserts each one landed.

Run targeted only:
    cd files && python3 -m unittest tests.test_early_sweep_zero_guard -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
EARLY = os.path.join(STAGE, "early_acquire.py")

SENTINEL = [{"eventId": "sr:match:keep-me"}]

FAKE_CURL = '''#!/usr/bin/env python3
import json, os, sys
from datetime import datetime, timezone
args = sys.argv[1:]
out = args[args.index("-o") + 1]
url = args[-1]
scenario = os.environ["FAKE_SCENARIO"]
def ms(y, mo, d, h, mi, s=0):
    return int(datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).timestamp() * 1000)
def ev(eid, ko, home="Home FC", away="Away FC"):
    return {"eventId": eid, "estimateStartTime": ko,
            "homeTeamName": home, "awayTeamName": away,
            "totalMarketSize": 10}
def page64():
    # Recorded 22:01 / 22:14 shape: 64 events, 2 early, 53 outside
    # the early window, 9 SRL.
    events = [ev("sr:match:77708596", ms(2026, 12, 24, 0, 0)),
              ev("sr:match:78100636", ms(2026, 12, 24, 2, 0))]
    events += [ev("sr:match:9%04d" % i, ms(2026, 12, 24, 11, 0))
               for i in range(53)]
    events += [ev("sr:match:8%04d" % i, ms(2026, 12, 24, 1, 0),
                  home="Sim FC Srl") for i in range(9)]
    return {"bizCode": 10000, "data": {"totalNum": 64, "tournaments": [
        {"name": "Test League", "events": events}]}}
def boundary():
    events = [ev("sr:match:before", ms(2026, 12, 23, 22, 59, 59)),
              ev("sr:match:first", ms(2026, 12, 23, 23, 0, 0)),
              ev("sr:match:last", ms(2026, 12, 24, 4, 59, 59)),
              ev("sr:match:after", ms(2026, 12, 24, 5, 0, 0))]
    return {"bizCode": 10000, "data": {"totalNum": 4, "tournaments": [
        {"name": "Test League", "events": events}]}}
body = None
if "pcUpcomingEvents" in url:
    n = url.split("pageNum=")[1].split("&")[0]
    state = os.environ["FAKE_CURL_STATE"]
    count = int(open(state).read() or 0) if os.path.exists(state) else 0
    count += 1
    open(state, "w").write(str(count))
    if n != "1":
        body = {"bizCode": 10000, "data": {"totalNum": 64, "tournaments": []}}
    elif scenario == "persistent_rate":
        body = {"bizCode": 19411, "innerMsg": "Rate Limit Exceeded"}
    elif scenario == "rate_then_ok" and count == 1:
        body = {"bizCode": 19411, "innerMsg": "Rate Limit Exceeded"}
    elif scenario == "null_then_ok" and count == 1:
        body = {"bizCode": 10000, "data": {"totalNum": None, "tournaments": []}}
    elif scenario == "genuine_zero":
        body = {"bizCode": 10000, "data": {"totalNum": 0, "tournaments": []}}
    elif scenario == "boundary":
        body = boundary()
    else:
        body = page64()
elif "factsCenter/event" in url:
    body = {"bizCode": 10000, "data": {"markets": []}}
else:  # sportList
    body = {"bizCode": 10000, "data": {}}
with open(out, "w", encoding="utf-8") as f:
    json.dump(body, f)
sys.stdout.write("200")
'''


class TestEarlySweepZeroGuard(unittest.TestCase):
    def _run(self, tmp, scenario, fixtures=None):
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        curl = os.path.join(bindir, "curl")
        with open(curl, "w", encoding="utf-8") as f:
            f.write(FAKE_CURL)
        os.chmod(curl, 0o755)
        work = os.path.join(tmp, "run")
        os.makedirs(os.path.join(work, "raw"))
        with open(EARLY, encoding="utf-8") as f:
            src = f.read()
        # Same rewrites the run-folder sync performs, aimed at tmp and
        # at the recorded 24 Dec window (23:00Z 23 Dec to 04:59:59Z
        # 24 Dec is 00:00:00 to 05:59:59 WAT on 24 Dec).
        for old, new in [
            ('WORK = "/home/hatch/workspace/daily-runs/2026-12-06"',
             'WORK = %r' % work),
            ("datetime(2026, 12, 5, 23, 0, 0", "datetime(2026, 12, 23, 23, 0, 0"),
            ("datetime(2026, 12, 6, 4, 59, 59", "datetime(2026, 12, 24, 4, 59, 59"),
            ('"date": "2026-12-06"', '"date": "2026-12-24"'),
        ]:
            self.assertIn(old, src, "sync template string moved: %s" % old)
            src = src.replace(old, new)
        script = os.path.join(work, "early_acquire.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(src)
        with open(os.path.join(work, "early_events.json"), "w") as f:
            json.dump(SENTINEL, f)
        if fixtures is not None:
            with open(os.path.join(work, "fixtures.json"), "w") as f:
                json.dump(fixtures, f)
        env = dict(os.environ)
        env["PATH"] = bindir + os.pathsep + env["PATH"]
        env["FAKE_SCENARIO"] = scenario
        env["FAKE_CURL_STATE"] = os.path.join(tmp, "curl_state")
        env["SWEEP_19411_BACKOFF_S"] = "0"
        env["SWEEP_19411_MAX_RETRIES"] = "5"
        proc = subprocess.run([sys.executable, script], capture_output=True,
                              text=True, env=env, cwd=work, timeout=120)
        return proc, work

    def _early_events(self, work):
        with open(os.path.join(work, "early_events.json")) as f:
            return json.load(f)

    def test_rate_limit_page_retries_into_recorded_64(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "rate_then_ok")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("bizCode 19411", proc.stdout)
            self.assertIn("page 1: 1 tournaments, 64 events (totalNum=64)",
                          proc.stdout)
            self.assertIn("kept in window: 2", proc.stdout)
            self.assertEqual([e["eventId"] for e in self._early_events(work)],
                             ["sr:match:77708596", "sr:match:78100636"])

    def test_totalnum_null_page_retries_into_recorded_64(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "null_then_ok")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("totalNum is null", proc.stdout)
            self.assertEqual(len(self._early_events(work)), 2)

    def test_persistent_rate_limit_aborts_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "persistent_rate")
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertIn("WITHOUT writing early_events.json", proc.stdout)
            self.assertEqual(self._early_events(work), SENTINEL)

    def test_genuine_zero_fails_closed_when_fixtures_prove_early(self):
        fixtures = [
            {"eventId": "sr:match:77708596", "ko": "2026-12-24 01:00:00+01:00",
             "early_pass_window": True, "home": "A", "away": "B",
             "league": "Test League"},
            {"eventId": "sr:match:78100636", "ko": "2026-12-24 03:00:00+01:00",
             "early_pass_window": True, "home": "C", "away": "D",
             "league": "Test League"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "genuine_zero", fixtures=fixtures)
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertIn("fixtures.json proves 2 early", proc.stdout)
            self.assertEqual(self._early_events(work), SENTINEL)

    def test_genuine_zero_without_proof_is_an_honest_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "genuine_zero")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(self._early_events(work), [])

    def test_window_boundaries_wat(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run(tmp, "boundary")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual([e["eventId"] for e in self._early_events(work)],
                             ["sr:match:first", "sr:match:last"])


if __name__ == "__main__":
    unittest.main()
