---
id: goat-telegram-poller
title: G.O.A.T. — Telegram poller, every 5 min
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-02T01:47:40
  every: 5m
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Poll the G.O.A.T. Telegram bot for Peter's messages and reply to them (telegram-agent, landed 2 Dec 2026). Run: `flock -n ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/telegram_agent_poll.lock python3 ~/workspace/goals/daily-oracle-report-pipeline/files/telegram_agent.py poll --window-seconds 240`. The flock lock is the single-instance guard (two processes polling one token get a 409 from Telegram); if a previous window is still running, the new invocation exits 0 at once. The window (240 s) is shorter than the 300 s cadence, so invocations never overlap. The token is read from the project .env (TELEGRAM_BOT_TOKEN via goat_env.py) — NO credential in this command, no --token flag. This poller is INBOUND-ONLY: it reads Peter's messages and replies to them; it never sends the board on its own. It may answer questions about the board/codes/status/withheld reasons from the run-folder records, re-send the codes, and re-book ONE named missing slip via the E8 recodes tool ONLY with Peter's explicit instruction in that message AND all gates passing (the recodes tool is staged, not live — until it lands, re-book requests are refused fail-closed and logged). It may NOT book, re-book, or change the board without the explicit instruction + gates; place a bet or stake money; select or change any market; or touch verdicts.json / slips.json / codes.json or any delivery artifact. Free-form questions/requests escalate to the main agent (OQ-TA-01, Peter 1 Dec 2026): the agent logs the escalation and replies "I've passed this to a coding agent — they'll answer in the main chat." On a quiet run expect one line: `telegram-agent poll: 0 updates, 0 handled, 0 duplicates` — end with a one-line internal note and NO chat message. Only report to this chat if the poll itself failed (409 Conflict = a webhook is set or a second poller is running — stop and check getWebhookInfo; 401 = token invalid — stop, never print the token; 403 = bot blocked or Start never pressed — Peter must press Start; transport error = safe to re-run, dedup on update_id means no reply is ever sent twice). Never book, never send the board, never deliver.
