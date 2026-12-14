---
id: daily-oracle-morning-scoring
title: GOAT AI — morning scoring, daily 06:45
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 06:45:00
timeout_secs: 1800
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
C-PLUS SUPERSEDES (Peter, 12 Dec 2026 16:18 WAT; F-350): every fixture analysed, story selector assigns the market (story pick or story-aligned fall-through, no max-edge assignment). Negative EV/value/confidence/data-thin/story/evidence/raw-edge/M1 never prevent analysis, assignment or making slips: printed labels + ranking penalty only, slips fill penalty-ranked cleanest-first to category max/band with band ceilings enforced. Headline scoring = slip legs as shipped with clean/labelled split; board-only labelled scored separately. No bet only kicked-off/no-markets/no-data/SRL. This supersedes any slip-eligibility/board-only wording below. Directive register: files/DIRECTIVE_REGISTER.md.

F-351 SUPERSEDES (Peter, 12 Dec 2026; merged PR #213; C-plus F-350 stands): every fixture analysed, story selector assigns the market (story pick or story-aligned fall-through, no max-edge assignment). Negative EV/value/confidence/data-thin/story/evidence/raw-edge/M1 never prevent analysis, assignment or making slips: printed labels + ranking penalty only, slips fill penalty-ranked cleanest-first to category max/band with band ceilings enforced. Headline scoring = slip legs as shipped with clean/labelled split; board-only labelled scored separately. No bet only kicked-off/no-markets/no-data/SRL. F-351 audit fixes: push-market EV unconditional everywhere, EV = P(win)*odds + P(push) - 1, headline confidence is true win probability, win/push/lose printed for DNB/AH; one aligned definition — exact or chosen same-side fall-through, opposite-side/family-only is unaligned, labelled, penalty-ranked; halves/both-halves claims shrink toward implied (keep 35% of excess) until 7 scored days prove otherwise; booking backfills after drops from the penalty-ranked pool, shortfalls renamed to achieved odds on every surface (achieved-odds headings), drop_summary reports unique tuples/instances/fixtures; upstream batches carry no edge gate and cron bodies carry no gate flags (GOAT_PHASE3_EDGE_GATE / GOAT_D42_NON_SENIOR_EXCLUSION are not exported); validator R27 warns labelled selections, fails unlabelled ones; Under legs pivot, never ship; rationale regenerated from the final assigned market/fields, leg-level labels for non-verdict legs; xG chunk shrink on credit refusal + xG coverage gate; checklist close-out (C-plus rank keys, board-scoped) + WhatsApp ledger self-record. This supersedes any slip-eligibility/board-only/gate wording below. Directive register: files/DIRECTIVE_REGISTER.md.

LABELLED SCORING (C-plus, F-350): headline scoring is shipped slip legs with a clean/labelled split; board-only labelled selections are graded separately and never enter headline/calibration/CLV/tracker. Labels rank, never block.
GOAT AI Morning Scoring — score yesterday's board, every morning at 06:45 WAT. This is the FINAL word on yesterday's board: the 23:59 nightly scorecard grades "so far" and leaves legs pending; this run settles them. It never picks, never books, never changes the morning board, never stakes money.

Date and run folder: yesterday in Africa/Lagos. Run folder ~/workspace/daily-runs/<yesterday>/ (YYYY-MM-DD). The script lives in ~/workspace/goals/daily-oracle-report-pipeline/files/ — run it from there with python3. Export GOAT_RUN_DIR to the run folder before running any script.

GUARD — read this first: if the run folder has no verdicts.json, there is nothing to score. Deliver one honest line in this chat ("Nothing to score for <yesterday> — no board was built") and stop. Never invent a board, never guess a result. If only the early pass exists (early_verdicts.json, no morning verdicts), score that and say so plainly. If the script exits 2, that is the honest guard, not a failure.

Steps, in order:
1. Run the loop: `python3 morning_scoring.py` (no arguments — it defaults to yesterday, WAT). It fetches yesterday's final results (gismo + BetExplorer second source, matched by sr:match: id only), scores every selection W/V/P/U/L at flat 1 unit with CLV + Brier (same scoring.py --write the pipeline uses, plus the sharp flags when sharp_closing.json exists in the run folder), upserts the day into hidden_files/calibration_tracker.json (merge, never duplicate — re-running a day replaces its row), writes <run>/postmortem_<yesterday>.json + postmortem_<yesterday>.html, and rebuilds files/calibration_tracker.html. It prints a plain-English summary — use its numbers, never recompute them by hand.
2. Verify on disk before delivering: calibration_tracker.json still has one row per date (no duplicate for yesterday); postmortem_<yesterday>.html exists in the run folder; calibration_tracker.html exists and shows the new day count. If the fetch failed but results.json already existed, the loop scored from the file and flagged it — say so plainly in the delivery.
3. Cross-check against last night's scorecard if it exists: compare the settled counts (won/lost/push) with the scorecard's headline. A mismatch on a leg that was already settled last night is a defect to report, not a rounding difference — say so plainly and do not silently overwrite it.
4. Deliver in this chat: the post-mortem strip — attach <run>/postmortem_<yesterday>.html, with the script's plain-English summary (legs settled, won, lost, push, hit rate vs mean claimed confidence, profit in units, return, best win, worst miss, CLV, how many legs still have no result and why) plus the calibration tracker progress (N of 30 scored days). Main chat only — no Telegram, no WhatsApp for this strip.

If any step fails, say so plainly in this chat with the step name and the error. If the fetch fails and no results.json exists, the script exits 1 and writes nothing — report that plainly ("results unavailable for <yesterday>, nothing scored") and do not invent scores. Do NOT run the full loader or touch goat_history.db — the 11:32 loader refresh picks up the final scores.json and the tracker on its own.

Standing rules: SRL fixtures are never scored or shown (they are dropped at acquisition). A leg is never marked won or lost on a guess — fixtures with no final result stay unscored with the reason. Unavailable data is recorded as "Not publicly available", never estimated. Confidence is agent judgement until 30 scored days exist — say so whenever the strip is delivered.

P2 DAY-EFFECT REFIT (14 Dec 2026): morning_scoring.py refits the joint-honesty day-effect (rho/day_sd) from every settled daily-runs/*/scores.json into files/p2_day_effect.json after the final scores land, fail-open (an insufficient refit keeps the previous measured fit; kill switch GOAT_P2_JOINT_HONESTY=0). No extra step: just confirm the 'P2 day-effect refit:' line in the run output and report its status/rho/n. Manual equivalent: `python3 p2_joint_xg.py --refit`. The 23:59 scorecard does not refit (partial day).

PAIRED HARM SETTLEMENT VERIFY (P0-6, record-only, 14 Dec 2026): also verify yesterday's paired settlement: `<run>/goals_rich_paired.jsonl` and `<run>/goals_rich_harm_<yesterday>.json` exist; report settled / still-pending / cumulative live n / harm status from the script's printed line. HARM → surface the flag file (`goals_rich_harm_flag_<yesterday>.json`) and its recommendation in this delivery the same morning; the kill switch stays human-only, never flip it. Reconstructed pairs are labelled, excluded from the verdict and the 30-unit gate — never merge them into the live feed. INSUFFICIENT below 30 live paired units is expected and honest.
