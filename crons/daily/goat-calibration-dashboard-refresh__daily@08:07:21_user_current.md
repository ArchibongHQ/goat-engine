---
id: goat-calibration-dashboard-refresh
title: G.O.A.T. — calibration dashboard morning refresh, daily 07:30
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: '@user.current'
  time: 08:07:21
timeout_secs: 1800
metadata:
  tags: [cron:timing-window:3600s]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false}'
  presentation_locale: en-US
---
G.O.A.T. calibration dashboard — morning refresh (goal-owned, daily ~07:30 WAT, after the morning scoring of yesterday's board).

Each run:
1. Run the dashboard generator (read-only against the scored archive): `python3 ~/workspace/.jarvis/idea-executions/97e8c526-4daf-48f6-a817-51ca282b57e3/scratch/generate_calibration_dashboard.py`. It recomputes every figure on the dashboard from goat_history.db + the evaluator baseline and writes dashboard_data.json next to itself. Never edit the generator to change a figure; if it errors, report the failure in the main chat and leave the dashboard exactly as it is.
2. Compare the new snapshot with the previous one (the file's prior content / the dashboard's current as-of date). If no new scored day landed and no figure changed, stop quietly — no chat message, no artifact edit.
3. If a new scored day landed or any figure changed, update the dashboard artifact (slug g-o-a-t-calibration-dashboard) with the new figures via an artifact edit: same ten sections, same labels, same flag rules (flag when |gap| >= 10 points and n >= 30; "too few picks to judge" below n=30; "No picks in this band" for empty bands; "Not publicly available" for missing closings), only the numbers, the as-of date and the days-scored progress change. Keep confidence labelled as agent judgement until the 30-day fitted calibration is approved; never add staking advice or a fitted-model claim. Report the refresh briefly in the main chat (new day added, headline hit rate vs claimed, days scored of 30).
4. Log the run to the daily log ~/memory/YYYY-MM-DD.md (one line: refreshed / no change / failed with reason). Never edit MEMORY.md. Never touch the board, codes, verdicts or any run-folder file. Never book.

This job keeps the dashboard living: each morning it reflects the newly settled selections and retains all prior days' history toward the 30-day fitted-model decision. If the morning scoring loop (built separately) feeds the dashboard directly, this job still runs as the safety net and stays quiet when there is nothing new.
