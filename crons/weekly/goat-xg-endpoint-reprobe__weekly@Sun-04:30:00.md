---
id: goat-xg-endpoint-reprobe
title: GOAT AI xG endpoint re-probe, Sundays 04:30
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 04:30:00
  dow: [Sun]
timeout_secs: 900
metadata:
  tags: [cron:exact-time]
  presentation_locale: en-US
---
Weekly xG re-probe of the reachable SportyBet and Sportradar endpoints (Gap 3, approved 17 Dec 2026). On 16 Dec 2026 every reachable endpoint was probed and none carried real xG (0/152 fixtures, APWin shadow 20/152 separate). This job repeats that probe weekly so the answer never rests on one day.

Status: defined in the repo, NOT live. Enable only after the change merges and the live pipeline files are synced. Do not create a live cron from this file before then.

Run, in order:
1. Pick the most recent run folder under ~/workspace/daily-runs/ that holds an events.json.
2. Dry-run first: `python3 files/xg_reprobe.py --events ~/workspace/daily-runs/<date>/events.json --dry-run` from the live pipeline files directory. It must list 19 endpoints and make no requests.
3. Real run: `python3 files/xg_reprobe.py --events ~/workspace/daily-runs/<date>/events.json --out ~/workspace/daily-runs/xg-reprobe/xg_reprobe_latest.json --history ~/workspace/daily-runs/xg-reprobe/xg_reprobe_history.jsonl` (create the xg-reprobe folder first). One sample fixture, one paced request per endpoint, free logged-out surface only. Never add a host, a key, a login or a paid source.

Exit codes: 0 means the probe completed (xG found or not). 2 means it refused and wrote no record; report the refusal reason and stop. 3 means incomplete (rate limited or every request failed); report it as incomplete, never as 0% xG, and do not retry the same day.

Report one line to this chat: date, xG found count over answered endpoints with the percent, status, and any endpoint that newly carries xG by name. A newly found xG endpoint is a finding for a decision, not a licence to wire it into picks: no selection, probability or slip changes from this job. APWin shadow coverage stays separate and is never pooled into the real xG rate. Never book, never send a board.
