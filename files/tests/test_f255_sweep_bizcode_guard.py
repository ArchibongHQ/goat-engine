#!/usr/bin/env python3
"""F-255 (10 Dec 2026): sweep.py treats a SportyBet bizCode 19411
rate-limit page as an empty page — silently writes an empty /
truncated fixtures.json.

On 10 Dec the sweep hit 19411 twice: attempt 1 wrote an EMPTY
fixtures.json, attempt 2 stopped early at 81 fixtures. A 19411 page
is never an empty page (the stubbed pages below carry exactly the
10 Dec shape: {"bizCode": 19411, "innerMsg": "Rate Limit Exceeded"}
with data None).

These tests run sweep.py as a subprocess with a fake `curl` on PATH
(the sweep shells out to curl; no network is touched). The fake serves
19411 for the first N page-1 fetches, then 10000 pages. Backoff is
env-tunable (SWEEP_19411_BACKOFF_S=0) so the retry test runs in
milliseconds; production default is 60s growing.

Run targeted only:
    cd files && python3 -m unittest tests.test_f255_sweep_bizcode_guard -v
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
SWEEP = os.path.join(STAGE, "sweep.py")

# 2026-12-10 12:00 UTC — inside the 10 Dec WAT window.
KO_MS = int(datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)

FAKE_CURL = """#!/bin/bash
# Fake curl for the F-255 sweep test: serves canned listing pages.
# Usage by sweep.py: curl -s -m 30 -A <ua> -o <out> -w %{http_code} <url>
out=""; url=""; prev=""
for a in "$@"; do
  if [ "$prev" = "-o" ]; then out="$a"; fi
  prev="$a"; url="$a"
done
n=$(echo "$url" | grep -o 'pageNum=[0-9]*' | cut -d= -f2)
count=$(cat "$FAKE_CURL_STATE" 2>/dev/null || echo 0)
count=$((count + 1)); echo "$count" > "$FAKE_CURL_STATE"
if [ "$n" = "1" ] && [ "$count" -le "$FAKE_CURL_19411_COUNT" ]; then
  printf '{"bizCode":19411,"innerMsg":"Rate Limit Exceeded","message":"rate limit"}' > "$out"
elif [ "$n" = "1" ]; then
  printf '{"bizCode":10000,"data":{"totalNum":1,"tournaments":[{"name":"Test League","events":[{"eventId":"sr:match:123","estimateStartTime":'"$FAKE_CURL_KO_MS"',"homeTeamName":"Home FC","awayTeamName":"Away FC","totalMarketSize":10}]}]}}' > "$out"
else
  printf '{"bizCode":10000,"data":{"totalNum":1,"tournaments":[]}}' > "$out"
fi
printf '200'
"""


class TestSweepBizcodeGuard(unittest.TestCase):
    def _run_sweep(self, tmp, rate_limit_count):
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        curl = os.path.join(bindir, "curl")
        with open(curl, "w", encoding="utf-8") as f:
            f.write(FAKE_CURL)
        os.chmod(curl, 0o755)
        work = os.path.join(tmp, "run")
        os.makedirs(os.path.join(work, "raw"))
        env = dict(os.environ)
        env["PATH"] = bindir + os.pathsep + env["PATH"]
        env["FAKE_CURL_STATE"] = os.path.join(tmp, "curl_state")
        env["FAKE_CURL_19411_COUNT"] = str(rate_limit_count)
        env["FAKE_CURL_KO_MS"] = str(KO_MS)
        env["SWEEP_19411_BACKOFF_S"] = "0"
        env["SWEEP_19411_MAX_RETRIES"] = "5"
        proc = subprocess.run(
            [sys.executable, SWEEP, "--work", work, "--date", "2026-12-10"],
            capture_output=True, text=True, env=env, timeout=120)
        return proc, work

    def test_rate_limit_retries_to_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run_sweep(tmp, rate_limit_count=2)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("bizCode 19411 rate limit (attempt 1/5)", proc.stdout)
            self.assertIn("bizCode 19411 rate limit (attempt 2/5)", proc.stdout)
            with open(os.path.join(work, "fixtures.json")) as f:
                fixtures = json.load(f)
            self.assertEqual([x["eventId"] for x in fixtures],
                             ["sr:match:123"])

    def test_persistent_rate_limit_aborts_without_writing_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, work = self._run_sweep(tmp, rate_limit_count=99)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("bizCode 19411 rate limit persists after 5 attempts",
                          proc.stdout)
            self.assertIn("WITHOUT writing fixtures.json", proc.stdout)
            self.assertFalse(os.path.exists(os.path.join(work, "fixtures.json")),
                             "a rate-limited read must never write fixtures.json")
