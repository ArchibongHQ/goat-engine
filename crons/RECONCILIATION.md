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
14 Dec ~12:17 WAT, then re-verified after the C-PLUS restore below
(14 Dec ~12:34 WAT) via `cron.status` and disk-copy body hashes
(body = bytes after the frontmatter `---`):

| Job | Enabled | Next run (WAT) | Body bytes | Body SHA-256 |
|---|---|---|---|---|
| daily-oracle-prep | true | Mon 14 Dec 2026 22:00 | 8,263 | `b9804bf3f50046414d9f119469bd67388a8e8e421b04281c200066f03ecb2a4e` |
| daily-oracle-early-pass | true | Mon 14 Dec 2026 22:00 | 18,922 | `78948cf41ec37f6301fcd62b603587f22e26fb8d41e579c67145370538215692` |
| daily-oracle-pipeline (main) | true | Tue 15 Dec 2026 01:00 | 61,577 | `a234c294d2e8202c5553c61aff06b278bc95b57eacdc35ed040a597fc64136b2` |
| daily-oracle-midday-refresh | **false (held 14 Dec)** | null | 17,920 | `a13ee853e5fc165d4fc85ca978de39103f73e73894587c235c85efe669d9fbac` |

Apply proof (first sync, pre-C-PLUS-restore): each disk-copy body
SHA-256 equalled the patched body file SHA-256 from the 14 Dec
patch slice. Disk-copy mtimes (WAT):
prep 11:02:30, early 11:03:49, midday 11:03:07, main 11:06:48.
The main body was therefore applied at ~11:06 WAT, after the
11:01-11:05 apply-proof note that recorded it as built-not-applied;
that note is superseded by the hash equality above (re-verified
~11:58 and ~12:17 WAT). Do not re-apply the main body.

Frontmatter: identical to the previous repo copies for prep, early
and main. Midday differs in exactly one line: `enabled: false`
(held), where the previous repo copy said `enabled: true`.

Anchors verified in the synced bodies: prep `02:00 run` 0,
`C-PLUS` 0 (prep does not analyse; not a decision body);
early `C-PLUS` 1, `WITHHELD` 7, `Slip eligibility is separate` 0,
`story selector LIVE step` 0, `board-only, in no slip` 0;
main `C-PLUS` 1, `WITHHELD` 9, `02:00 run` 0,
`board-only, in no slip` 0;
midday `C-PLUS` 1, `INFORMATION-ONLY DROPS` 1, `news_invalidates` 1,
`market_no_longer_offered` 1, `REVISED-BOARD RUN-ROOT RULE` 1,
`FLAG-ONLY` 1, `02:00 pipeline` 0, `supported legs only` 0,
`Slip eligibility is separate` 0, `board-only, in no slip` 0.
Secret scan of the four synced files (bot-token, bearer, API-key
assignment, GitHub-token and `sk-` patterns): 0 matches.

Midday re-enable proof gate (Tue 15 Dec, before 12:00 WAT): midday
stays disabled until the coordinator verifies, in order — still
disabled with next run null and last run Sun 13 Dec 13:15:20 WAT;
body SHA still `a13ee853...9fbac` with the anchors above; the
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

C-PLUS drift closed (14 Dec 2026, coordinator decision option (a)):
the exact 12 Dec `C-PLUS SUPERSEDES (Peter, 12 Dec 2026 16:18 WAT;
F-350)` paragraph from the prior repo copies was restored as the
first body paragraph of the live early, main and midday cron bodies
(prep unchanged: it does not analyse and is not in the decision-cron
test), preserving every other patched rule, anchor, schedule and
enabled state (midday stays disabled/held; prep and early next run
Mon 14 Dec 22:00 WAT; main Tue 15 Dec 01:00 WAT). The stale midday
gating segment (`Slip eligibility is separate` ... `board-only, in
no slip` ... labelled legs never entering the headline) contradicted
C-plus (every fixture's story market; labels are a ranking penalty,
never a block; headline = shipped slip legs), so it was replaced
with the exact corresponding segment already live in the early/main
APPROVED METHOD paragraph (`Labels never block (F-351, ...)`),
making that paragraph identical across early, main and midday.
Under-direction pivoting / never ship Under is unchanged. The three
bodies above were then re-synced live -> repo byte-for-byte; body
hashes and anchors in the table/anchor list are the post-restore
values (superseding early `6df2453b...`, main `d597b6fd...` and
midday `9d430e6b...` from the first sync). Secret scan of the four
synced files: 0 matches. `test_cplus_text_in_decision_crons` is
expected to pass on this re-sync, leaving CI at the known 18.

C-PLUS drift closed for the remaining decision bodies (14 Dec 2026,
~12:53 WAT): the live morning-scoring and nightly-scorecard bodies
carried only mixed-case `C-plus` (in the F-351 paragraph) and no exact
`C-PLUS` paragraph, while their repo copies passed
`test_cplus_text_in_decision_crons`. The exact 12 Dec
`C-PLUS SUPERSEDES (Peter, 12 Dec 2026 16:18 WAT; F-350)` paragraph
(695 bytes, identical in all five repo decision bodies) was restored
as the first body paragraph of both live bodies, preserving every
other rule, schedule and enabled state. Read-back (`cron.status` +
disk-copy hashes, body = bytes after the frontmatter `---`):

| Job | Enabled | Next run (WAT) | Body bytes | Body SHA-256 |
|---|---|---|---|---|
| daily-oracle-morning-scoring | true | Tue 15 Dec 2026 06:45 | 6,655 | `ee0e665c844228478beecf85341d873cd587a1a7b3a214a44332d463981f0ea9` |
| daily-oracle-nightly-scorecard | true | Mon 14 Dec 2026 23:59 | 8,137 | `026311c668473f81d32746d2ab4abbdef16f592cbbe0b989d2ad576699fe9dcf` |

Pre-restore body hashes: morning 5,958 bytes
`5f5fb8cf5f0c424b1da10b747a6973306fd64d698f4218aacc0681c49e176cc0`,
nightly 7,440 bytes
`e138ca2f8a858ffcf204b8cb159b6ae6898c3f2fcc60b0fa1fe54e99cda01e87`;
each grew by exactly 697 bytes (paragraph + blank line) and the
post-restore disk files hash-match the expected prepend byte-for-byte
(morning file 7,250 bytes
`c0d76b9208e95fcf5aa2c2adca70a7c42e82d8cfe2c220babf1b97fce0e884a6`,
nightly file 8,734 bytes
`4bcacd716baaec88dda8133893b8bcd2f4eab001f85014be25fbfffa61348a87`).
Anchors in both synced bodies: exact `C-PLUS` 1, `F-351 SUPERSEDES` 1,
`LABELLED SCORING` 1, `only slip-eligible` 0,
`board-only, in no slip` 0, gate-flag exports
(`GOAT_PHASE3_EDGE_GATE` / `GOAT_D42_NON_SENIOR_EXCLUSION` set to 1) 0.
Secret scan of both synced files (bot-token, bearer, API-key
assignment, GitHub-token and `sk-` patterns): 0 matches. All five
decision bodies (early, main, midday, morning, nightly) now open with
the exact C-PLUS paragraph; prep, early, main and midday repo copies
were re-verified byte-identical to live in the same pass.

Residuals recorded, not hidden by this sync: (1) both live bodies
retain the long F-349 `LABELLED SCORING (Peter, 12 Dec 2026, option A;
F-349)` paragraph under the C-PLUS/F-351 supersedes headers; the short
`LABELLED SCORING (C-plus, F-350)` form in the prior repo copies was
not live, so the byte-for-byte sync replaces it with the live text.
(2) The prior repo morning-scoring copy carried a
`P2 DAY-EFFECT REFIT (14 Dec 2026)` paragraph (merged in the P2
day-effect commit) that was never applied to the live cron body; the
byte-for-byte sync removes it from the repo copy. The refit itself is
in `morning_scoring.py` code; whether the cron note should be applied
live is a coordinator decision, not made here.
`test_cplus_text_in_decision_crons` is expected to pass on this
re-sync, leaving CI at the known 18.

Residuals closed (14 Dec 2026, ~13:02 WAT, coordinator decision to
apply both): paragraph-level, text-only live edits, schedules and
enabled state preserved. (1) In both live morning-scoring and
nightly-scorecard bodies the long F-349 `LABELLED SCORING (Peter,
12 Dec 2026, option A; F-349)` paragraph (560 bytes) was replaced
with the exact short prior-repo form `LABELLED SCORING (C-plus,
F-350): headline scoring is shipped slip legs with a clean/labelled
split; board-only labelled selections are graded separately and
never enter headline/calibration/CLV/tracker. Labels rank, never
block.` (229 bytes). (2) The exact prior-repo
`P2 DAY-EFFECT REFIT (14 Dec 2026)` paragraph (519 bytes) was
appended after the Standing rules paragraph in live morning-scoring
only; nightly does not refit. Read-back (`cron.status` + disk-copy
hashes, body = bytes after the frontmatter `---`), then re-synced
live -> repo byte-for-byte (`cmp` clean for both files):

| Job | Enabled | Next run (WAT) | Body bytes | Body SHA-256 |
|---|---|---|---|---|
| daily-oracle-morning-scoring | true | Tue 15 Dec 2026 06:45 | 6,845 | `e5dfc79cd131a77acfeb74adf5036b78deb3c31c70fea465e55e7ad34aa7695d` |
| daily-oracle-nightly-scorecard | true | Mon 14 Dec 2026 23:59 | 7,806 | `a8386f94a322e0955994f61f6336dc257d77b83ca952f3cb07a7fe9933b5c8f2` |

Deltas exactly as predicted: morning 6,655 -> 6,845 bytes
(-331 short-for-long, +521 P2 paragraph + blank line; file 7,440
bytes `6051c2bebf41c6a26766d947d72981831363eccb291020667050128ae53019f6`),
nightly 8,137 -> 7,806 bytes (-331; file 8,403 bytes
`a47634f8d879de5a1fd65bd60e201efd0c8ec0bab3a7208793fd56a07b3335bc`).
Anchors in both synced bodies: exact `C-PLUS` 1, `F-351 SUPERSEDES`
1, `LABELLED SCORING (C-plus, F-350)` 1, `option A; F-349` 0,
`only slip-eligible` 0, `board-only, in no slip` 0, gate-flag
exports (`GOAT_PHASE3_EDGE_GATE` / `GOAT_D42_NON_SENIOR_EXCLUSION`
set to 1) 0; `P2 DAY-EFFECT REFIT` 1 in morning, 0 in nightly.
Secret scan of both synced files (bot-token, bearer, API-key
assignment, GitHub-token and `sk-` patterns): 0 matches.
`test_cplus_text_in_decision_crons` is expected to pass, leaving CI
at the known 18, name-identical to the expected-18 list. The
tonight-first merge hold on this PR still stands; this is a branch
update, not a merge.

## 29 Dec 2026 cron sync disposition and allowlist

Dry-run before this disposition, repo origin/main c80576a9 against
saved goal crons: 33 in-sync, 7 refuse-saved-only, 4
refuse-repo-only and 1 refuse-schedule-mismatch. The schedule
mismatch was the OddxG AI Mode acquisition owner: repo flat
schedule daily@00:05:00 with top-level timezone Africa/Lagos,
saved nested kind daily, timezone Africa/Lagos, time 00:05:00.
The repo owner frontmatter now uses the nested shape, and the sync
canonicalises flat and nested forms only when kind, time,
timezone, interval and anchor all match.

Repo-only history is disabled in the repo so a restore cannot
fire it: daily Feeling Lucky 06:30, superseded by the live
30-minute Feeling Lucky job, and 30-minute status updates, kept
not live, now carry enabled false. Pipeline watchdog and temp
guard already carried enabled false. Temp guard had no line in
the older repo-only list above; it is recorded here as disabled
history with no live counterpart, pending a coordinator decision
to confirm it dead or restore it deliberately. Calibration
dashboard refresh is no longer repo-only in the 29 Dec dry-run.

The machine-read allowlist below is the only accepted drift.
Each entry names the exact file, expected enabled state, job id,
canonical schedule (semicolons stand in for the schedule key
pipe separators), owner, review date and reason, each key once.
An expired entry, an unlisted file, a duplicate or malformed
entry or key, or an enabled, id or schedule change returns to
refusal. Repo-only entries accept only while disabled. A repo
and saved pair whose enabled states differ also refuses, so a
live enabled job cannot hide behind a disabled repo record. No
live job is edited, deleted, enabled, disabled or rescheduled by
this record; disabled saved-only jobs still need one-by-one
retire-or-record decisions before their review date.

<!-- cron-sync-allowlist:start -->
- saved-only | minutely/deepseek-goat-impl-progress-15min__interval@15m.md | enabled=true | id=deepseek-goat-impl-progress-15min | schedule=at=2026-12-19T15:51:42;every=15m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=chat-bound coordinator progress job, retire when the DeepSeek queue closes
- saved-only | minutely/goat-daily-ops-closeout-watch__interval@15m.md | enabled=true | id=goat-daily-ops-closeout-watch | schedule=at=2026-12-22T19:06:42;every=15m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=chat-bound operations closeout watch, keep live and review with the coordinator queue
- saved-only | daily/apwin-xg-shadow-daily-coverage__daily@08:00:00.md | enabled=false | id=apwin-xg-shadow-daily-coverage | schedule=kind=daily;time=08:00:00;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=disabled saved-only shadow job pending retire-or-record decision
- saved-only | daily/oracle-audit-agent-daily__daily@15:00:00.md | enabled=false | id=oracle-audit-agent-daily | schedule=kind=daily;time=15:00:00;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=disabled saved-only audit job pending retire-or-record decision
- saved-only | minutely/goat-ai-progress-5min__interval@5m.md | enabled=false | id=goat-ai-progress-5min | schedule=at=2026-12-12T21:47:40;every=5m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=disabled saved-only progress job pending retire-or-record decision
- saved-only | minutely/goat-backfill-resume-after-loader__interval@30m.md | enabled=false | id=goat-backfill-resume-after-loader | schedule=at=2026-12-17T09:04:58;every=30m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=disabled saved-only backfill job pending retire-or-record decision
- saved-only | minutely/goat-today-board-2026-12-21__interval@5m.md | enabled=false | id=goat-today-board-2026-12-21 | schedule=at=2026-12-21T09:37:40;every=5m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-01-12 | reason=disabled date-named saved-only job pending retire-or-record decision
- repo-only | daily/goat-feeling-lucky__daily@06:30:00.md | enabled=false | id=goat-feeling-lucky | schedule=kind=daily;time=06:30:00;timezone=Africa/Lagos | owner=coordinator | review=2027-03-29 | reason=disabled history superseded by the live 30-minute Feeling Lucky job
- repo-only | minutely/goat-30min-status-updates__interval@30m.md | enabled=false | id=goat-30min-status-updates | schedule=at=2026-12-05T23:04:58;every=30m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-03-29 | reason=disabled history kept not live
- repo-only | minutely/goat-pipeline-watchdog__interval@30m.md | enabled=false | id=goat-pipeline-watchdog | schedule=at=2026-12-06T02:00:00;every=30m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-03-29 | reason=disabled history kept not live
- repo-only | minutely/goat-temp-guard__interval@5m.md | enabled=false | id=goat-temp-guard | schedule=every=5m;kind=interval;timezone=Africa/Lagos | owner=coordinator | review=2027-03-29 | reason=disabled history with no live counterpart pending confirm-dead or restore decision
<!-- cron-sync-allowlist:end -->
