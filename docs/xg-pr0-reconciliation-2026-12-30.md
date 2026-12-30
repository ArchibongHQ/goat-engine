# xG PR 0 reconciliation — Oracle Agent run of 2026-12-30

Status: one-day reconciliation spike, docs only. No product code, no merge, no
deploy, no booking, no codes, no delivery, no staking. PR 838 untouched.
Base head: `683607d3608fc5c14071f62af5470900faee05a7` (`origin/main` at time of
branching).

Oracle Agent working tree was inspected read-only. Scratch reproductions lived
in `C:\Users\HP PC\AppData\Local\Temp\opencode\pr0`.

## 1. Root cause: empty merged table after the run

`C:\Users\HP PC\Documents\ORACLE\ORACLE Agent\.tmp\xg\team_xg_table.json` is
now `{}` — 2 bytes, mtime `2026-12-30T05:18:27Z` (local WAT `06:18:27`).

Cause: `tools/sync_cloud_news.py` `sync_xg()` mirrors **every**
`data/xg/*.json` blob from the cloud `data` branch into `.tmp/xg/` with
`out_path.write_text(raw, encoding="utf-8")` (lines 297–328). It has no guard
against an empty or shrinking table.

At `2026-12-30T05:18:27Z` the worker log records:

- line 50214 `[sync_cloud_news] news:0 xg:13 - no news_intel files for 2026-12-30`
- line 50224 the same sync repeated at 05:18:28Z

`origin/data` currently holds 13 JSON files under `data/xg/`, including
`data/xg/team_xg_table.json` whose blob is 2 bytes (`{}`, blob
`9e26dfeeb6e641a33dae4961196235bdb965b21b`). The `data` branch has not added a
new xG commit since `2026-11-02`; its last commit is `2026-11-10`. Local mtimes
of all 12 `understat_adv_<League>_<season>.json` files and
`team_xg_table.json` all equal `05:18:27Z`, matching the 13-file sync.

Timeline (UTC):

1. `05:00:00Z` daily-run starts; acquisition runs and rebuilds a 3885-team
   table (`[acquire_daily] build_xg_table ok [xg-table] 3885 teams ...`, line
   50105; coverage line 50185 shows `74/76 fixtures ... xg blocks 76/76`).
2. `05:18:27Z` `sync_cloud_news` copies the 13 cloud JSONs over `.tmp/xg/`;
   the cloud `{}` replaces the 3885-team local table.
3. `05:18:27.986Z` `unified-batch@scrape-complete` starts; the gapfill sidecar
   pass (lines 50247–50249) runs `step xg: ok rows=19837 (+0)`,
   `step xg-fallback: ok rows=3685 (+0)`, and
   `step xg-table-rebuild: skipped:xg-fallback added no new rows, nothing to
   merge`. `gapfill_daily.py` `_prep_xg_rebuild` only rebuilds when fallback
   added rows, so nothing repairs the overwritten table.
4. `05:20:32Z` the report's `method_2026-12-30.json` is stamped (its xG flags
   come from the sidecar snapshot taken before the overwrite). The table left
   on disk is `{}`.

Scratch reproduction: rebuilding from the local source records produced 3885
teams (`google_ai` 3580, `understat` 190, `fotmob` 115), exit 0. Mirroring the
13 `origin/data:data/xg/*.json` blobs into the scratch `.tmp/xg` (same
write-text loop as `sync_xg`) changed the table from 3885 teams to 0 teams
(2 bytes, `{}`).

## 2. Root cause: `build_xg_table exit=1` reported as success

The `exit=1` messages occurred on three previous days, not today:

- line 21473 (`2026-12-21T05:01Z`)
- line 37676 (`2026-12-26T08:06Z`)
- line 43547 (`2026-12-28T05:05Z`)

Each is followed by a successful post-fallback `build_xg_table ok` (lines
21463/21466, 37679, 43550). On 2026-12-21 the same pass also logged
`fetch_fotmob_xg FAILED ([Errno 13] Permission denied ... fotmob_xg.json.tmp)`
at line 21472, exposing concurrent writers on `.tmp/xg`.

Scratch reproduction of the exact failure: holding an exclusive Windows handle
on `.tmp\xg\team_xg_table.json.tmp` and running the verbatim Oracle
`tools/build_xg_table.py` returned:

- exit code `1`
- last stdout line:
  `[xg-table] understat=165 teams, fotmob-added=189, sofascore-added=0, fbref-added=0 teams, ai-mode-added=3580 teams, proxy-added=0 teams, xga-estimated=295`
- stderr ending:
  `PermissionError: [Errno 13] Permission denied: '.tmp\\xg\\team_xg_table.json.tmp'`

That matches `build_xg_table.py` ordering: it prints the tier-count line
(lines 510–515), then writes/replaces `team_xg_table.json` via a fixed temp name
`team_xg_table.json.tmp` (lines 521–524). A concurrent acquisition/live-xG pass
holding that temp file on Windows makes `tmp.replace`/write raise an unhandled
`PermissionError`.

It reads as success because `tools/acquire_daily.py` logs:

```python
status = "ok" if proc.returncode == 0 else f"exit={proc.returncode}"
tail = (proc.stdout or proc.stderr or "").strip().splitlines()
note = tail[-1] if tail else ""
print(f"[acquire_daily] build_xg_table {status} {note}")
```

Stdout is non-empty (the counts line), so the stderr traceback is discarded and
only the counts line is shown after `exit=1`; the next post-fallback retry then
succeeds. Related stale wording: `acquire_daily` docstring says default 25 while
code default is 40; `gapfill_daily` comments say 40 while constant is 60.

## 3. Coverage verified from source records

Source files: Oracle `tools/build_xg_table.py` rebuilt from the raw inputs in
scratch (since Oracle's on-disk table is now `{}`), plus
`C:\Users\HP PC\Documents\ORACLE\ORACLE Agent\.tmp\oracle_engine\method_2026-12-30.json`
(83 records) and `.tmp\top39_final_2026-12-30.json`.

### Method records (`method_2026-12-30.json`)

- 83 records; `xg_present` true **76**, false **7**.
- Side-level provenance (all 83): `google_ai` 116, `gismo-proxy` 14,
  `understat` 13, `fotmob` 9, `gismo-proxy-recent5` 5, blank/empty 9.
- Pair provenance, all 83:
  `google_ai/google_ai` 51, `understat/understat` 6, `fotmob/fotmob` 4,
  `google_ai/gismo-proxy` 4, `gismo-proxy/gismo-proxy` 4,
  `gismo-proxy-recent5/gismo-proxy-recent5` 2, `gismo-proxy/google_ai` 2,
  `google_ai/` 2, `/google_ai` 3,
  `google_ai/gismo-proxy-recent5` 1, `google_ai/understat` 1,
  `google_ai/fotmob` 1, `None` 2.

### Picked 20 (`records` with a `pick`; 16 are on `selectedTop39`, 4 have
`status=PICK` outside `selectedTop39`)

All 20 have `xg_present=true`. Pair provenance (sums to 20):
`google_ai/google_ai` 9, `understat/understat` 3, `fotmob/fotmob` 2,
`google_ai/understat` 1, `google_ai/gismo-proxy-recent5` 1,
`gismo-proxy-recent5/gismo-proxy-recent5` 1, `gismo-proxy/gismo-proxy` 1,
`google_ai/gismo-proxy` 1, `gismo-proxy/google_ai` 1. Sides: `google_ai` 22,
`understat` 7, `fotmob` 4, `gismo-proxy` 4, `gismo-proxy-recent5` 3.

### `team_xg_table.json` reconstruct (`build_xg_table.py` from raw inputs)

- Row tally: 3885 rows — `google_ai` **3580**, `understat` **190**,
  `fotmob` **115**. (No `gismo-proxy` rows because the rebuild has no
  `--proxy-stats` argument; proxy provenance is a sidecar tier.)
- Lookup across all 83 fixture sides: `google_ai` 118, `understat` 13,
  `fotmob` 11, no table row 24 (the 24 include proxy-only sides and the
  no-source fixtures). Pair lookup: 52 `google_ai/google_ai`, 6
  `understat/understat`, 5 `fotmob/fotmob`, 1 `google_ai/understat`, 1
  `google_ai/fotmob`, 7 `google_ai/None`, 5 `None/google_ai`, 6 `None/None`.
- Lookup across the picked 20: sides `google_ai` 22, `understat` 7, `fotmob` 4,
  no table row 7 (the 7 proxy sides). Pairs: 9 `google_ai/google_ai`, 3
  `understat/understat`, 2 `fotmob/fotmob`, 1 `google_ai/understat`, 2
  `google_ai/None`, 1 `None/google_ai`, 2 `None/None`.

### Reconciling the plan numbers, including the "25-team cap"

Corrected line:

- `76/83` fixtures have an xG block (`xg_present=true`; 7 have none). Confirmed.
- **63** fixtures have both sides from a non-proxy source: 51
  `google_ai/google_ai` + 6 `understat/understat` + 4 `fotmob/fotmob` + 1
  `google_ai/understat` + 1 `google_ai/fotmob`. The old label "63 both-side
  measured" is wrong under the ruling that `google_ai` is low-confidence and
  proxy is never measured: only **10** are both-side real measured
  (`understat/understat` 6 + `fotmob/fotmob` 4), **12** have at least one real
  measured side (adds the two mixed pairs), and 51 are both-side Google AI Mode.
- AI Mode 51 both-side pairs confirmed (`google_ai/google_ai` = 51); 116
  `google_ai` sides in all 83.
- Understat 6 both-side pairs confirmed (13 Understat sides total). FotMob 4
  both-side pairs confirmed (9 FotMob sides total).
- Cap reconciliation: the "25 teams" figure is stale. Current Oracle code:
  - `tools/acquire_daily.py` `ORACLE_XG_FALLBACK_MAX_TEAMS` default **40**
    (line 512; comment says raise 25→40 on 2026-11-23; docstring still says 25).
  - `tools/gapfill_daily.py` `DEFAULT_XG_FALLBACK_MAX_TEAMS = 60`
    (`ORACLE_GAPFILL_XG_MAX_TEAMS`, default 60; comments still say 40).
  - `tools/fetch_xg_fallback.py` itself has **no cap**; it queries the supplied
    team list (optionally residual-filtered after reading the table).
  - `workflows/markets_v3.md` documents `ORACLE_XG_FALLBACK_MAX_TEAMS` default
    40 (25→40 on 2026-11-23).
  - Today's residual lists were only 2 teams (`Fortune`, `Medina United FC`,
    25-byte `teams_fallback_today.txt` and `teams_gapfill_today.txt`); both
    passes reported `fresh=0 added=0 kept=3685` (lines 50107, and gapfill step
    `xg-fallback rows=3685 (+0)`).
  - `ai_mode_xg.json` has 3685 accumulated entries (2239 with `fetched_at`,
    1446 without; `preserve` union default). The 51 pairs / 3580 table rows are
    therefore served from the **cumulative cache**, not from today's capped
    fetch. The cap was raised (25→40/60), not bypassed mid-run, and the cache
    is not bounded by the per-run cap. Plan wording "cap 25" should be corrected
    to "per-run residual cap 40 (acquire) / 60 (gapfill), cumulative AI Mode
    cache 3685".

## 4. Existing Muse work: PR 1220 and the 409-file branch

### PR 1220 (open draft)

`#1220 fix(xg): restore Oracle xG funnel verbatim, plumbing only`, head
`fix/oracle-xg-restore-20261230`, base `main` (`683607d3`), 9 commits dated
2026-12-30T12:13Z–13:35Z, mergeable. Files (38 total):

- `files/oracle_xg/`: 33 verbatim Oracle files + `HASH_MANIFEST.json`
  (acquire_daily, atomic_io, build_xg_table, compute_league_baselines,
  compute_referee_cards, daily_store, dns_bootstrap, fetch_fbref,
  fetch_football_data_uk, fetch_fotmob, fetch_fotmob_api, fetch_fotmob_xg,
  fetch_sofascore, fetch_xg, fetch_xg_fallback, football_data_features,
  football_data_team_map, football_data_uk/*, lib/*, scrape_fixtures,
  scrape_google_ai, stats_sidecar_features, swarm_dispatch, xg_extract,
  xg_funnel, xg_proxy).
- `files/oracle_xg_plumbing.py`: Oracle-order runner (fetch_xg → fotmob →
  sofascore → fbref → build → fallback residual cap 25 → build), hash manifest,
  `apply_table` (sets `confidence="low"` for `google_ai`,
  `"estimated"` for estimated/proxy), football-data stale catch-up
  (20h/3h) and apply preserving `src`.
- `files/aimode_pack_producer.py`: writes teams file, runs football-data,
  runs Oracle chain, loads/applies table, bypasses bundle xG with structured
  table, writes `football_data_chain.json`, `oracle_xg_chain.json`,
  `events_oracle_xg_applied.json`.
- `files/stage_run_chain.py`: stages `oracle_xg` tree and verifies hashes,
  stages `oracle_xg_plumbing.py`.
- `files/gate_modules_manifest.json`, `requirements.txt`,
  `files/tests/test_oracle_xg_plumbing.py` (asserts cap 25, src preserved,
  google_ai low confidence, manifest hashes, football-data plumbing).

### Branch `fix/oracle-409-verbatim-20261230` (no PR yet)

Head `8a3da249`; 13 commits above `origin/main` (contains PR 1220's 9 commits
plus 4 commits `33179f1e`, `dcea98a2`, `22806aae`, `8a3da249`). Adds 423 files
under `files/oracle_full/` (409 verbatim Oracle files + HASH_MANIFEST + data
assets), `files/oracle_full_plumbing.py` (anti-shadow import roots, hash
verify, fenced missing modules, hfpts input wiring), extends staging/checking
for `oracle_full`, updates gate manifest/requirements, 8 test files (156 tests
total over the branch). `files/oracle_xg` is identical to PR 1220; only
`files/oracle_xg_plumbing.py` differs slightly (5 insertions/9 deletions).

What provisional PR 1–4 would duplicate if started fresh:

- PR 1 (copy Oracle xG tools verbatim + hash/plumbing) duplicates PR 1220
  commits `384234af`, `3f48d3bb`, `53c060c6`, `3f029ba2`, `cf84a55f`,
  `6b3ae7e1`.
- PR 2 (AI Mode fallback cap/out paths/bundle bypass) duplicates
  `53c060c6`, `cf84a55f`, `6b3ae7e1` and the plumbing already in PR 1220.
- PR 3 (football-data adoption) duplicates `204623b1`, `c2f7a8ef`, `e06ab407`.
- PR 4 (full Oracle tree/consumption) duplicates the stacked 409 branch's
  `33179f1e`..`8a3da249`, which already contains PR 1220.

Genuinely missing plumbing (not in either branch):

1. **Cloud sync clobber guard** — `sync_cloud_news.sync_xg` still overwrites
   the local table with cloud `{}`; neither branch touches `sync_cloud_news.py`.
   Needs skip/refuse empty or shrinking `team_xg_table.json` (and a test).
2. **Cap parity in plumbing** — PR 1220 hard-codes `CAP = 25` and
   `test_cap25`; Oracle live code uses 40 (acquire) / 60 (gapfill). Align
   defaults/env or explicitly document chosen parity.
3. **Concurrent `.tmp/xg` write race** — verbatim `build_xg_table.py` uses a
   fixed `.json.tmp` and raises on Windows lock; `acquire_daily` hides stderr.
   Plumbing fix: serialize/retry or unique temp names around the verbatim
   copy, surface stderr when exit != 0 (do not edit verbatim Oracle files without
   updating hash manifest).
4. **Provenance bridge to OddxG weights** — OddxG already has
   `files/xg_provenance.py` (REAL/PROXY/MIRRORED; `GOAT_PROXY_XG` default
   reduce) but PR 1220 only emits `src`/`confidence` on events; it does not
   feed those into OddxG's xg_prep/xg_join weighting or per-side provenance
   labels. Needed: map `understat`/`fotmob`/`football-data` → real (1.0),
   `google_ai` → low-confidence (not measured, keep `src google_ai`),
   `gismo-proxy`/`gismo-proxy-recent5` → proxy/recent5 reduced weights (proxy
   0.5, mirrored 0.25, real 1.0), never counted as measured.
5. **Duplicate AI Mode owner** — OddxG already has `aimode_xg.py` +
   `aimode_acquisition_owner.py` cron and consumers; PR 1220 runs Oracle
   `fetch_xg_fallback.py` directly. Decide one owner/schedule to avoid double
   Google AI Mode queries, and keep the existing queue/consumers or wire them
   to the Oracle adapter.
6. **Coverage/provenance reporting label** — today's Telegram reports
   (messages 3118/3119, `05:24:24.988Z`/`05:24:25.695Z` in Oracle
   `.tmp/delivery_ledger.json`) had no explicit xG coverage/provenance label;
   xG appeared only inside model/evidence text. Oracle's coverage log line
   50185 has counts but the report/delivery layer does not state them. PR 0
   leaves delivery untouched; track for a later reporting slice.

## 5. Proxy ruling (recorded, not changed in PR 0)

Keep Oracle authoritative hfpts default `reduce` mode. Proxy stays at reduced
weight (proxy 0.5, mirrored 0.25, real 1.0), is never counted as measured xG,
and provenance is separated per side. Do not invent a new drop-mode default.
Record the engine difference: Oracle's directive tree treats proxy more
strictly (no lambda entry, no xG credit, data-quality penalty) while hfpts is
authoritative for picks; do not silently substitute one engine for the other.
Google AI Mode rows keep `src google_ai` with Oracle's low-confidence penalty.

## 6. What PR 1 should be after reconciliation

PR 1 should **continue PR 1220** (`fix/oracle-xg-restore-20261230`) rather than
open a duplicate branch. Add only the missing plumbing on top, keeping all
`files/oracle_xg/` copies byte-identical to Oracle under the hash manifest:

1. Cloud-sync guard + test (empty/shrinking `team_xg_table.json` never
   overwrites the local table; rebuild remains available).
2. Cap parity decision in `oracle_xg_plumbing.py` (align with 40/60 or set
   explicit env defaults; replace `test_cap25`).
3. Windows-safe atomic writer/retry or serialization around the xG chain, and
   propagate stderr/last-error diagnostics instead of the current
   stdout-only tail.
4. Provenance bridge from adapter output into OddxG `xg_provenance` weights and
   per-side labels under the ruling above.
5. Single AI Mode owner decision to prevent duplicate Google queries.
6. Keep football-data work already in PR 1220; leave the 409 full-tree branch
   (`fix/oracle-409-verbatim-20261230`) as its own stacked PR once PR 1220
   lands, not merged into PR 1.

## Evidence commands used (abbreviated)

```powershell
# Oracle state / mtimes / table content
Get-Content .tmp\xg\team_xg_table.json
python -c "import json,collections; d=json.load(open('.tmp/xg/ai_mode_xg.json')); print(len(d), collections.Counter(bool(v.get('fetched_at')) for v in d.values()))"
git -C '<oracle>' show origin/data:data/xg/team_xg_table.json
git -C '<oracle>' ls-tree -r --long origin/data -- data/xg

# Coverage / provenance from source records
python -X utf8 -c "<load method_2026-12-30.json, tally xg_present/xg_src, rebuild table in scratch via tools/build_xg_table.py, lookup sides>"

# Scratch reproductions
# 1) rebuild from raw records -> 3885 teams, exit 0
# 2) mirror 13 origin/data data/xg/*.json files over scratch table -> 0 teams / 2 bytes
# 3) hold exclusive Windows handle on team_xg_table.json.tmp; run tools/build_xg_table.py ->
#    exit 1, stdout last line counts line, stderr PermissionError [Errno 13]

# Existing Muse work
gh pr view 1220 --json number,title,state,isDraft,headRefName,commits,files
git fetch origin fix/oracle-409-verbatim-20261230 fix/oracle-xg-restore-20261230
git diff --stat origin/fix/oracle-xg-restore-20261230 origin/fix/oracle-409-verbatim-20261230
```
