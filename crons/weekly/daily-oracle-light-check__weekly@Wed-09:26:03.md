---
id: daily-oracle-light-check
title: G.O.A.T. — midweek light check, Wednesdays 09:26
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 09:26:03
  dow: [Wed]
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. midweek light check (Wednesdays). Read the scoring data since Sunday (scores.json / results.json in ~/workspace/daily-runs/ and the nightly scorecards): (1) calibration drift — claimed confidence vs actual hit rate by odds band and by market family over the Sun–Tue window; flag any band off by more than 5 points or any family ROI worse than −15%. (2) Worst misses — the highest-confidence losses since Sunday, one line each with what it teaches. Deliver a brief report to this chat EVERY run, even when there is nothing to flag (a short 'all clear' so Peter knows the check ran). This check is informational only: it flags, it does not issue new recommendations, it does not change any code, book any code, or place any bet. When a flag is significant, the main agent (main thread) acts on it — within delegation, a fix is built in staging and landed through the normal gates (suite green, board delivered); if it needs a standing-rule change, a calibration change, or Peter's approval, it is brought to Peter. Do not edit MEMORY.md; observations go to the daily log ~/memory/YYYY-MM-DD.md.
