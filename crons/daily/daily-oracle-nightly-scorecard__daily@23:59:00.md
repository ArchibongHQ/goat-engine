---
id: daily-oracle-nightly-scorecard
title: GOAT AI — Nightly Scorecard, 23:59 run
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 23:59:00
timeout_secs: 1800
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
C-PLUS SUPERSEDES (Peter, 12 Dec 2026 16:18 WAT; F-350): every fixture analysed, story selector assigns the market (story pick or story-aligned fall-through, no max-edge assignment). Negative EV/value/confidence/data-thin/story/evidence/raw-edge/M1 never prevent analysis, assignment or making slips: printed labels + ranking penalty only, slips fill penalty-ranked cleanest-first to category max/band with band ceilings enforced. Headline scoring = slip legs as shipped with clean/labelled split; board-only labelled scored separately. No bet only kicked-off/no-markets/no-data/SRL. This supersedes any slip-eligibility/board-only wording below. Directive register: files/DIRECTIVE_REGISTER.md.

LABELLED SCORING (C-plus, F-350): headline scoring is shipped slip legs with a clean/labelled split; board-only labelled selections are graded separately and never enter headline/calibration/CLV/tracker. Labels rank, never block.
GOAT AI Nightly Scorecard — grade today, every night at 23:59 WAT. This is the third daily board: it scores the day's picks so far (matches still playing stay PENDING; the morning scoring is the final word). It never picks, never books, never changes the morning board, never stakes money.

Date and run folder: today in Africa/Lagos. Run folder ~/workspace/daily-runs/<today>/ (YYYY-MM-DD). All scripts live in ~/workspace/goals/daily-oracle-report-pipeline/files/ — run them from there with python3. Export GOAT_RUN_DIR to the run folder before running any script.

GUARD — read this first: if the run folder has no verdicts.json, there is nothing to score. Deliver one honest line in this chat ("Nothing to score today — no board was built") and stop. Never invent a board, never guess a result. If only the early pass exists (early_verdicts.json, no morning verdicts), score that and say so plainly.

Steps, in order:
1. Fetch today's results so far: `python3 results_fetch.py --run-dir <run> --date <today>` — final scores via gismo + BetExplorer second source, matched by sr:match: id only. Matches still playing or with no result yet are left unsettled (they show as PENDING on the board).
2. Score the day: `python3 scoring.py --run-dir <run> --write` — grades every pick W/V/P/U/L at flat 1 unit, computes CLV, and writes scores.json with the league, senior-vs-junior and confidence-band splits plus the rolling 7/30-day tables (the rolling reader uses past days' FINAL morning scores.json files only — never today's partial numbers).
3. Build the nightly settlement record: `python3 nightly_settlement.py --run-dir <run> --date <today> --write` — writes <run>/settlement.json, one record per fixture in events.json (not only shipped picks): final + half-time score, last pre-kickoff odds for every scored candidate, and the model's numbers. Fixtures with no result yet stay PENDING with their model numbers and closing odds recorded; disputed results stay ungraded, never guessed. Exit 2 means nothing to settle — the honest guard, not a failure.
4. Build the board, both flavours: `python3 build_scorecard.py --run-dir <run> --out <run>/scorecard.html` and `python3 build_scorecard.py --run-dir <run> --out <run>/scorecard-whatsapp.html --flavour whatsapp`. The builder prints the headline — use its numbers, never recompute them by hand.
5. Deliver in this chat: attach <run>/scorecard.html, with the headline in plain English (legs graded, won, lost, push, hit rate, profit in units, return) and how many legs are still pending. The board itself carries the full detail (every fixture, every slip, families, leagues, age groups, confidence bands, CLV, what the day teaches).
6. Telegram: send the same file as a document — `python3 send_telegram.py send-document --file <run>/scorecard.html --ledger ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/telegram_nightly_ledger.json --run-date <today>`. The scorecard has its own ledger (the sender hardcodes the report ledger name, so a separate ledger file keeps the two boards apart). A Telegram failure is logged and reported here, and never blocks the chat delivery.
7. WhatsApp: create a runonce cron `goat-whatsapp-scorecard-<today>` for 00:05 WAT (Africa/Lagos), delivering to chat 63900d8c-9e95-41f7-9cae-791f1141a763, goal-owned (goal:daily-oracle-report-pipeline). Its body: send <run>/scorecard-whatsapp.html as a file attachment with the same plain-English headline, PLUS a short text scorecard for the Feeling Lucky slip, read from the Feeling Lucky row of the slips table in scorecard-whatsapp.html (columns: Slip, Code, Legs booked of planned, Won, Lost, Push, Pending, Status, Slip odds, Notional return): "Feeling Lucky — <date> (<code>): <W> won, <L> lost, <P> pushes, <N> pending. Slip <WON/LOST/PENDING>. Total odds <odds>, returned <return>." If there was no Feeling Lucky slip that day (row missing, or the code cell reads "WhatsApp only"), send "No Feeling Lucky slip yesterday — nothing to score." instead. Peter asked for this text scorecard on 11 Dec 2026, so the Feeling Lucky code appears in that one text line — that is the single exception to the no-codes-in-chat-text rule; no other code goes in chat text. The WhatsApp copy is the ONLY one that prints the Feeling Lucky code — the main-chat and Telegram copies show "WhatsApp only" in that cell, and this job must never paste the code in this chat or on Telegram.

If any step fails, say so plainly in this chat with the step name and the error, and deliver whatever is already built rather than nothing. If build_scorecard.py exits 2 ("nothing to score"), that is the honest guard, not a failure — report the one line and stop.

Standing rules: SRL fixtures are never scored or shown (they are dropped at acquisition). A leg is never marked won or lost on a guess. The morning scoring tomorrow is the final word — note the pending count so the morning run can check the night board's settled legs against it; any mismatch on a settled leg is a defect to report, not a rounding difference.

PAIRED HARM SETTLEMENT (P0-6, record-only, 14 Dec 2026): the nightly settlement step (step 3, nightly_settlement.py --write) also settles the goals-rich paired with/without feed leg-by-leg from tonight's scores and writes `<run>/goals_rich_paired.jsonl` (cumulative live pairs) + `<run>/goals_rich_harm_<today>.json`, so a HARM crossing flags the same day. Verify both exist and report the printed "paired harm settlement:" line (settled / still pending / cumulative live n / harm status) in the delivery. INSUFFICIENT below 30 live paired units is expected and honest — never pad it with reconstructed rows, which stay labelled and excluded from the verdict and the 30-unit gate. If status is HARM, surface `goals_rich_harm_flag_<today>.json` in this chat the same night with its recommendation; NEVER flip `global.goals_rich.kill_switch` yourself — that is Peter's decision. If the paired files are missing or the step warned, say so plainly; do not invent pairs. Morning scoring re-runs the same settlement as the final pass (idempotent).
