---
id: goat-fotmob-xg-refresh
title: G.O.A.T. — FotMob live xG refresh, 02:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 02:00:00
timeout_secs: 1800
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
FotMob live xG refresh for today's G.O.A.T. daily board (D-26, Peter 10 Dec 2026; D-73 caps 11 Dec 2026). The 22:00 prep fetches FootyStats xG for the top 40 top-league teams; this job tops it up with FotMob xG for the teams the prep left uncovered, before the morning xG join (pipeline step 6a). It fetches nothing else, analyses nothing, books nothing, and delivers nothing.

1. Run `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/fotmob_xg_refresh.py --run-dir <today's run folder> --date <today's date>` from the live files dir (the run folder is today's `~/workspace/daily-runs/<today's date>/`, created by the 22:00 prep). It reads today's `fixtures.json`, the prep manifest `xg_prep_<today's date>.json` and the prep rows `xg_rows_<today's date>.json`, picks the teams with no rows yet (all leagues, first-seen order, capped at 20 — D-73), discovers missing FotMob team-page URLs via search (2 credits each, max 80 discovery credits — D-73), fetches FotMob recent-form xG via the CLI (max 150 credits per chunk), and appends the rows to the same rows file the prep wrote. Success is only claimed after rows are re-read from disk and verified landed (verify_rows_landed); a refresh that fetched teams but landed no rows is a failure (exit 1), never a silent success. It also updates the prep manifest (sources, counts, `fotmob_refresh` block only) and writes the heartbeat `fotmob_xg_refresh_<today's date>.json` into the run folder.
2. Exit codes: 0 = refreshed and verified landed (partial coverage is reported, not fatal; nothing-to-do is also 0). 2 = refused (every chunk over budget — no rows appended, the prep's files untouched, the join proceeds FootyStats-only). 1 = failed (fixtures / manifest / rows unreadable, CLI crash, FotMob 401, or fetched-but-none-landed) — log it in the run log and continue; the join proceeds FootyStats-only and fails loudly on its own if the prep data is unusable. A refused or failed refresh NEVER blocks the pipeline and NEVER rewrites the prep's data.
3. The refresh must never touch the prep manifest's `status`, `run_date` or `stopped_early`: the morning join's freshness gate fails the whole xG step when `stopped_early` is set, so a refresh that stops early records its own `stopped_early` inside the `fotmob_refresh` block only. If the heartbeat shows a refusal or failure, the 02:00 run notes it and moves on — no re-run, no chat report.
4. No chat report on success — the morning join's report (`xg_join_<today's date>.json`) carries the FotMob coverage counts. If the refresh fails outright (no heartbeat written), report the failure in the main chat (chat 333a271d-42c3-4857-966f-3b789842441b) with what failed — that report is the only message this job ever sends.

Delivery: 06:00 board delivery is unchanged and stays with the 01:00 pipeline run. This job delivers nothing itself.
