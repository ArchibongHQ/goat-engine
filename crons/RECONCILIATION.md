# Cron reconciliation (F-351 slice C, 12 Dec 2026)

Repo cron bodies synced from the live goal `crons/` tree (read-only
source). Runonce bodies are one-off delivery jobs and are not synced;
they are excluded from this reconciliation.

## Differing bodies synced live -> repo (13)

- daily/daily-oracle-early-pass__daily@22:00:00.md
- daily/daily-oracle-midday-refresh__daily@12:00:00.md
- daily/daily-oracle-morning-scoring__daily@06:45:00.md
- daily/daily-oracle-nightly-scorecard__daily@23:59:00.md
- daily/daily-oracle-pipeline__daily@01:00:00.md
- daily/daily-oracle-prep__daily@22:00:00.md
- daily/goat-fotmob-xg-refresh__daily@02:00:00.md
- hourly/goat-backfill-per-minute-tracker__interval@1h.md
- minutely/goat-backfill-watchdog__interval@30m.md
- minutely/goat-closing-snapshot-t30__interval@5m.md
- minutely/goat-closing-sweep-t20__interval@5m.md
- minutely/goat-livescore-backfill-watchdog__interval@30m.md
- weekly/daily-oracle-weekly-review__weekly@Sun-09:26:03.md

After copying, stale pre-C-plus paragraphs were stripped from the
five board-decision bodies: the F-349 labelled-scoring paragraph and
the 11 Dec approved-method paragraph now state the C-plus rule
(labels plus ranking penalty, never block; headline = shipped slip
legs with clean/labelled split), and the rollout-flag exports no
longer set `GOAT_PHASE3_EDGE_GATE` or
`GOAT_D42_NON_SENIOR_EXCLUSION` (the upstream gate call is removed
from analyse_batch1/2/3.py; labels rank, never block).
`grep -r C-PLUS crons/daily` hits the five decision bodies.

## Live-only bodies added to repo (3)

- daily/goat-dropbox-backup__daily@11:00:00.md — depends on
  files/backup_to_dropbox.py, synced in the same slice.
- daily/goat-pipeline-health-check__daily@06:05:00.md
- minutely/goat-feeling-lucky__interval@30m.md — the live 30-minute
  job; supersedes the repo-only daily variant below.

## Repo-only bodies kept, not live (4)

Kept in the repo as history; none has a live counterpart, so
restoring crons from the repo must not recreate them without a
fresh decision:

- daily/goat-calibration-dashboard-refresh__daily@08:07:21_user_current.md
- daily/goat-feeling-lucky__daily@06:30:00.md — superseded live by
  the 30-minute goat-feeling-lucky job above.
- minutely/goat-30min-status-updates__interval@30m.md
- minutely/goat-pipeline-watchdog__interval@30m.md

## CI status route

`.github/workflows/ci.yml` runs `files/tests/run_tests.py` on push
and pull request to main (Python 3.12, LFS golden master fetched).
Check-run status could not be read from this environment (the
integration returns 403 on check-runs; no logged-in `gh`), so no
green/red claim is made. Workaround for whoever pushes: read the
Actions tab / `gh run list` with an authenticated session, or the
commit status on the PR page, before claiming CI evidence. Local
targeted-suite results are not CI evidence.

## 14 Dec 2026 cron body patches (permanent record)

The four patched daily bodies applied 14 Dec 2026 are synced live ->
repo byte-for-byte (frontmatter + body). Verified read-only
14 Dec ~12:17 WAT via `cron.status` / `cron.list` and disk-copy body
hashes (body = bytes after the frontmatter `---`):

| Job | Enabled | Next run (WAT) | Body bytes | Body SHA-256 |
|---|---|---|---|---|
| daily-oracle-prep | true | Mon 14 Dec 2026 22:00 | 8,263 | `b9804bf3f50046414d9f119469bd67388a8e8e421b04281c200066f03ecb2a4e` |
| daily-oracle-early-pass | true | Mon 14 Dec 2026 22:00 | 18,225 | `6df2453ba48dede701c1efc8f80dd9fd7000a0ebabb2e64143825e05bfddd77a` |
| daily-oracle-pipeline (main) | true | Tue 15 Dec 2026 01:00 | 60,880 | `d597b6fdbaada7e6f663d361c96bc66f98c272e6c5b1810a11414980f656bca5` |
| daily-oracle-midday-refresh | **false (held 14 Dec)** | null | 17,331 | `9d430e6beb8929b15dfa22060583dbc1c6334349c4abcd7ec455816291c1bd45` |

Apply proof: each disk-copy body SHA-256 equals the patched body file
SHA-256 from the 14 Dec patch slice. Disk-copy mtimes (WAT):
prep 11:02:30, early 11:03:49, midday 11:03:07, main 11:06:48.
The main body was therefore applied at ~11:06 WAT, after the
11:01-11:05 apply-proof note that recorded it as built-not-applied;
that note is superseded by the hash equality above (re-verified
~11:58 and ~12:17 WAT). Do not re-apply the main body.

Frontmatter: identical to the previous repo copies for prep, early
and main. Midday differs in exactly one line: `enabled: false`
(held), where the previous repo copy said `enabled: true`.

Anchors verified in the synced bodies: prep `02:00 run` 0;
early `WITHHELD` 7, `Slip eligibility is separate` 0,
`story selector LIVE step` 0; main `WITHHELD` 9, `02:00 run` 0;
midday `INFORMATION-ONLY DROPS` 1, `news_invalidates` 1,
`market_no_longer_offered` 1, `REVISED-BOARD RUN-ROOT RULE` 1,
`FLAG-ONLY` 1, `02:00 pipeline` 0, `supported legs only` 0.
Secret scan of the four synced files (bot-token, bearer, API-key
assignment, GitHub-token and `sk-` patterns): 0 matches.

Midday re-enable proof gate (Tue 15 Dec, before 12:00 WAT): midday
stays disabled until the coordinator verifies, in order — still
disabled with next run null and last run Sun 13 Dec 13:15:20 WAT;
body SHA still `9d430e6b...c1bd45` with the anchors above; the
information-only-drop clauses present; the run-root rule checked
against the latest delivered Tue board; Peter's authority still
standing and the morning board actually delivered. Enable is then
`enabled: true` only, no body edit in the same change, with
immediate read-back showing enabled and next run Tue 15 Dec
12:00 WAT (any other next run = disable again and report), final
verify by 11:45 WAT, hands off from 11:55 except to disable, and
fired/not-fired confirmed ~12:05 WAT. After a successful enable,
this record's midday `enabled: false` line is historical; a
follow-up sync records the enabled state.

Known drift exposed by this sync: the live early, main and midday
bodies contain no `C-PLUS` text, where the previous repo copies
carried the 12 Dec C-plus supersedes paragraph. The exact live
bodies are recorded as-is (never edited here to match the repo), so
`test_cplus_text_in_decision_crons` fails on this sync: CI is the
known 18 plus that one named failure. Closing it needs the C-plus
paragraph restored to the live cron bodies (then re-synced), or a
deliberate test change — a coordinator decision, not a silent edit
in this record. `only slip-eligible` fencing is absent from all three, but the
live midday body still carries one stale `board-only, in no slip`
line; that is part of the same drift to close.
