---
id: daily-oracle-prep
title: G.O.A.T. — night-before prep, 22:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 22:00:00
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false}'
  presentation_locale: en-US
---
Night-before prep for tomorrow's G.O.A.T. daily board (Peter, 5 Dec 2026). Tomorrow is the date after the run starts, in Africa/Lagos. This job warms the slow, date-independent work so the 02:00 run starts warm — it does NOT analyse, book, or deliver anything, and it must never touch the 22:00 early pass's own fixtures or book anything.

1. Create tomorrow's run folder ~/workspace/daily-runs/<tomorrow's date>/ if missing. Export GOAT_RUN_DIR to it before running any script.
2. Warm the Sportradar gismo season cache: every season in the guide's season list — stats_season_goals, stats_season_topscorers/topassists, stats_season_standings, stats_season_referees, stats_team_squad and the other season-level queries the acquire step reuses. Reuse valid cached raw files; fetch only what is missing or stale. Never invent a value; a query that fails is logged and retried by the 02:00 run, never faked.
3. Refresh the football-data.co.uk daily CSVs (21 divisions) into tomorrow's run folder, with the staleness check from the pipeline body; refresh beyondELO ratings and FootyMetrics league rates the same way.
4. Sweep tomorrow's fixtures from the SportyBet Nigeria API (S2 24-hour listing, paginated to an empty page) and take a FIRST odds snapshot per fixture (S4 event endpoint, paced, 19411-aware with retries — never cache a 19411 body as odds). Mark every snapshot PRELIMINARY in the run log: final odds are re-fetched by the 02:00 run's odds pass 1. Apply the permanent SRL guard (never acquire an SRL fixture).
5. RSS news fetch (BBC Sport + The Athletic, no key, no login): run `python3 rss_news.py --run-dir <tomorrow's run folder> --date <tomorrow's date>` from tomorrow's run folder (rss_news.py lives there once landed; the fixtures file it matches against is the sweep output from step 4). It writes `rss_news_<tomorrow's date>.json` (per-team rows, ≤6 per team). The fetch must never block the prep: a failed feed is logged in the output file and the other feed still runs, exit code is always 0. If the fetch fails outright (no file written), log it in `prep_<tomorrow's date>.json` and continue — the 02:00 run degrades to preview-only News, never to a failed run. Record the fetch in `prep_<tomorrow's date>.json`: feeds reached, items seen, teams with rows, fixtures with rows.
6. Livescore prep fetch (referee season averages + season top cards):
   run `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/livescore_fetch.py --date <tomorrow's date> --run-dir <tomorrow's run folder> --step prep --fixtures <tomorrow's run folder>/fixtures.json --enrich-cache <tomorrow's run folder>` from the goal files dir (the script lives there once landed; the fixtures file it matches against is the sweep output from step 4). It writes `livescore_prep_<tomorrow's date>.json` (per-fixture referee rows + per-season topcards blocks) and `livescore_fetch_log_<tomorrow's date>_prep.json`. One call per distinct referee (referee_seasonstats, TTL 300 s) and one per distinct season (topcards, TTL 600 s), ≤2 req/s, browser UA only, no token. Join key is the referee identity from gismo match_info (the landed enrich read path `match_info.data.referee`); season id is `match_info.data.season._id`, fallback `match._seasonid`, fallback tomorrow's day-list `_seasonid`; unknown → `season_unknown`, no call issued. n<10 = weak prior only, never a selection driver. At 22:00 the referee `_id` exists only for fixtures whose match_info is already in the warmed gismo cache — the rest are recorded `referee_pending_enrich` and resolve at the 03:00 enrich fill via the same fetcher (cache dedupes). Top cards resolve fully at prep. Player names appear only under `*_quarantined` keys and are never used in a pick, board row, or rationale. The fetch must never block the prep: a failed feed is logged and the other feeds still run; exit code is always 0 on a completed run (gate `prep_ok` or `prep_partial`). Record the fetch in `prep_<tomorrow's date>.json`: referees resolved by id / by roster / unresolved / pending, topcards seasons, calls ok/failed. Phase B (5 Dec 2026): the same `--step prep` call then runs H2H + match-get for every fixture (one `stats_h2h_versus` call + one `stats_match_get` call per fixture, ≤2 req/s, TTL 60 s each) and merges `livescore.h2h` + `livescore.match_get` into the same `livescore_prep_<tomorrow's date>.json`. Wall cap 30 min — if the cap is hit the remaining fixtures are recorded `phaseb_deferred_wall_cap` and the prep file still lands with the Phase A rows. H2H needs both team uids from the day-list; fixtures without uids are recorded `h2h_no_uids`, never an error. Names (managers/scorers) are stored under `*_quarantined` keys only.
7. Write prep_<tomorrow's date>.json into tomorrow's run folder: what was warmed, counts per source, what failed, and the snapshot's odds coverage. No chat report on success — the 02:00 run reads this file. If the prep fails outright (no sweep, no snapshot, season cache unusable), report the failure in the main chat (chat 333a271d-42c3-4857-966f-3b789842441b) with what failed and what the 02:00 run must redo — that report is the only message this job ever sends.

Delivery: 06:00 board delivery is unchanged and stays with the 02:00 run. This job delivers nothing itself.
