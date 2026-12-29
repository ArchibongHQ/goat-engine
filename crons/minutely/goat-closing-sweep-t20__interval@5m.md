---
id: goat-closing-sweep-t20
title: GOAT AI — closing-odds sweep (T-20), every 5 min
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-01T18:57:40
  every: 5m
timeout_secs: 300
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Every 5 minutes, capture SportyBet closing odds for today's fixtures that are 20 minutes from kickoff (ORACLE import item 5 — the closing leg of the score pipeline). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_odds.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos> --window-min 20 --extra-verdicts early_verdicts.json --pace-seconds 0.5`. The sweep reads today's verdicts.json plus the 22:00 early pass's early_verdicts.json (its 00:00–06:00 fixtures are captured too via --extra-verdicts; without it their CLV would fall back to the football-data consensus only); if verdicts.json does not exist yet (the 02:00 run has not produced a board), exit quietly — that is normal before ~05:00. "0 rows" is normal outside the 20-minute windows. Closing = the latest snapshot STRICTLY before kickoff (in-play/undated snapshots are dropped); the sweep's per-candidate capture + strict-before-kickoff rule produce the closing the morning scoring run uses for CLV. D-14 (10 Dec 2026): each tick appends a record to <run-dir>/closing_sweep_ticks.jsonl, and once the day's kickoffs have all passed the drivers write <run-dir>/closing_sweep_summary.json with explicit counts — scored candidates, with-close, and missing (a missing count of zero is a real number, not an absence of reporting). The sweep now covers every scored candidate (fixture-driven due), including fixtures with no shipped pick, and consults the previous day's artifacts for 00:00–00:35 WAT kickoffs. Never book, never send, never deliver a board. Silent on success: if the sweep ran and wrote its rows (or found no due fixtures), end the run with a one-line internal note and NO chat message. Only report to this chat if the sweep itself failed (an exception, a transport error, or a write failure). NOTE (split 5 Dec 2026, Peter approved): this job runs ONLY the T-20 sweep. The T-30m snapshot driver runs in the separate job goat-closing-snapshot-t30, offset ~2.5 minutes later, so each script gets its own execution window — the combined tick was timing out on SportyBet rate-limit backoffs. E3 (11 Dec 2026, Peter approved): shipped selections fetch first, requests paced --pace-seconds 0.5 (dropped from 1 on 11 Dec 20:30 WAT after evening-peak deadline hits: 19:42 tick failed bizCode 19411, 19:52 captured 18/27 deadline hit, 19:57 captured 7/29 deadline hit); summary carries coverage_pct + named missed fixtures; closing source tier recorded per pick, tiers never pooled in headline CLV.

SERVY CLOSING SWEEP LIVE (20 Dec 2026, no shadow): after each sweep tick, persist sweep state by running exactly `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_sweep_state.py --fixtures <run-dir>/fixtures.json --run-dir <run-dir> --state <run-dir>/closing_sweep_state.json`. The program itself reads the cumulative captured fixture ids from the closing artifacts, never one tick alone, so a price captured before state initialised is absorbed and never named missed. Coverage counts only fixtures whose kickoff has passed, because the T-20 sweep and the T-10 retry can still capture a fixture before kickoff. The due set is re-derived from disk after a restart, duplicate ticks capture once, missed fixtures keep a named reason, and coverage under 0.90 after a window passes exits 2 and is reported, never hidden.
