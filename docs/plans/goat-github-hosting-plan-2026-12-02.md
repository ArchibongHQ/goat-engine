# G.O.A.T. — GitHub Hosting Plan (DRAFT for Peter's approval)

> Superseded note, 23 December 2026: GitHub is code only and is not a deployment or hosting target. Hosting follows C-10 and C-18 in `docs/canonical-decisions-2026-12-23.md`: one server with Docker and Coolify isolated stacks and Cloudflare edge, provider, size, and exact total still blocked on load figures and exact quotes. This plan is history. Do not build from it.

**Date:** 2 Dec 2026 · **Status:** DRAFT — no implementation until Peter approves.
**Scope:** the daily G.O.A.T. pipeline only. The multi-user system is a separate
codebase and a separate decision (see §9, D9).

## Purpose

Host G.O.A.T. on Peter's private GitHub and work from there to manage coding and
updates properly, while the live deployment stays exactly as it is on this VM —
the scheduled jobs on this VM keep running the live pipeline. The repo becomes the
source of truth for code, configs, cron definitions and plan docs; the VM deploys
from it. Nothing about the pipeline's behaviour, schedules, delivery or rules
changes in this move. It is a change of *where code comes from*, not *what the
pipeline does*.

G.O.A.T. is a scheduled agentic workflow, not a web app: Python scripts + cron
jobs + a dated archive + a standalone HTML report, delivered daily 06:00 WAT.
There is no server, no login, no hosted service.

## 1. Principles

1. **Live deployment unchanged.** The 04:15 pipeline, 22:00 early pass, 12:00
   midday refresh, 5-minute sweeps/poller, 06:00 delivery and all rules (SRL guard,
   no Under picks, supported-only slips, booking codes only — never stake money)
   stay exactly as they are. A deploy never interrupts a running job.
2. **Repo is source of truth; the VM is deploy output.** After cutover, all code
   changes go through branches → `dev` → `release/*` → `main` → deploy. Direct
   edits to the live tree stop (one emergency exception, §4 step 8).
3. **Private repo, no secrets in git.** The `.env`, booking journals, codes and
   all live state stay on the VM forever. The first push is the highest-risk
   moment and is reviewed file-by-file.
4. **A failed run never deletes a previous good run.** Run folders are append-only
   archives; rollback touches code only.
5. **No deploy without a green suite.** The full test suite (2,038 tests, 2 Dec
   2026) gates every deploy, exactly as it already gates booking.

## 2. What goes in the repo

Measured 2 Dec 2026 (Section A — full inventory in the working files):

| | Size | Files |
|---|---|---|
| **IN — repo** | **~5.4 MB** | **~225** |
| **OUT — stays on the VM** | **~3.45 GB** | tens of thousands |

**IN:** the engine + verifier modules, the pipeline scripts (after the §3
rescue), the 72 test files + golden-master corpus (minus one file, §3), the 10
cron bodies as templates, `.env.example` (20 var names, no values), the plan docs
as `docs/plans/`, and the design/record docs (`findings_register.md`,
`PIPELINE_WIRING.md`, runbooks). Python 3.12.3, stdlib-only at top level.

**OUT:** the dated run folders (1 Dec: 1.4 GB, 2 Dec: 1.8 GB, ~1.5 GB/day),
`golden_master/corpus/inputs/events.json` (176 MB — see §3), `tests/tmp/`
(44 MB generated scratch), `__pycache__`, `hidden_files/` live state
(ledgers, locks, agent state), `.env` (chmod 600, never committed), booking
journals and `codes*.json` (live share codes), `~/workspace/scratch/` (16 GB),
and the Dec-1 `builds/` trees (837 MB, separate workstreams).

**Repo layout — the live layout, not a restructure.** The repo root is the goal
directory as it stands today:

```
goat-engine/                   # proposed name, §9 D1
├── README.md                  # what GOAT is / is not, quickstart
├── .env.example               # 20 var names, no values
├── .gitignore                 # §2.1
├── requirements.txt           # TO BE CREATED from an import scan (§3)
├── files/                     # the runnable code (canonical home after §3)
├── tests/                     # test_*.py, run_tests.py, golden_check.py, fixtures/
│   └── golden_master/         # corpus + manifests (events.json per §3)
├── crons/                     # the 10 job bodies as templates
├── docs/
│   ├── plans/                 # daily-oracle-plan docs (single copy)
│   ├── runbooks/              # day-30 fit runbook, stake-booking-guide, evidence convention
│   └── findings/              # findings_register.md, integration/merge reports
└── scripts/
    └── ops/                   # run_verifier_agent.sh; telegram_logout.py (candidate)
```

Deliberate decision: **no `src/` restructuring in v1.** An earlier layout draft
put code under `src/`, but the cron bodies reference `files/` by absolute path
dozens of times — restructuring would force a cron rewrite for no benefit. The
checkout lands at the exact path the crons already use
(`~/workspace/goals/daily-oracle-report-pipeline/` *is* the working tree), so
every absolute path stays valid.

### 2.1 `.gitignore` (summary — full text in the working files)

Secrets (`.env`, `*.env`, `*.pem`, `*.key`, `id_rsa*`, `credentials*`);
live state (`delivery_ledger.json`, `telegram*.json`, `*.lock`,
`booking_*journal*.json`, `codes*.json`, `booking_*.json`); run archives
(`/daily-runs/`, `**/raw/`, `**/events.json`, `**/verdicts*.json`,
`**/report.html`, `**/closing_odds/`); build scratch (`**/builds/`,
`**/live-backup-*/`); the oversize golden-master fixture (see §3); generated
test scratch and bytecode. Booking journals are deliberately matched broadly —
they carry live share codes and must never reach the repo.

## 3. Preconditions before the first push

Three things must be settled **before** any commit. They are preconditions, not
gitignore lines.

### 3.1 Rescue and reconcile the pipeline scripts (the big one)

There is no single canonical code directory today. Of the 29 `.py` files in the
2026-12-02 run folder, **22 exist only there** — including `acquire.py`,
`merge_main.py`, `book_main_slips.py`, `enrich_v2.py`, `regenerate_board.py`,
`sweep.py` — and **5 more have diverged** from their `files/` counterparts.
`files/run-folder/` holds a third copy of the regen-driver scripts, and
`files/patches/` holds deferred patches whose applicability is unverified.
Per script: pick the canonical copy, diff it against the other location(s),
land the winner in `files/`. Until this is done the repo is incomplete. This is
the first task of the landing, and it is the reason the repo cannot be created
by a simple `git init` today.

### 3.2 Golden-master `events.json` — 176 MB

GitHub rejects any single file over 100 MB, and the golden-master suite needs
this file (byte-for-byte reproduction test). The rest of the corpus (~9 MB) is
committable. **Decision D8 (§9):** Git LFS (note GitHub's free LFS storage /
bandwidth quotas), a trimmed fixture, or hosting the fixture outside git
(release asset / object storage) with a download step in test setup. The suite
cannot pass on a fresh clone until this is chosen.

### 3.3 `requirements.txt` does not exist

Top-level imports look stdlib-only, but this was never exhaustively verified.
Create it from a full import scan before the first clone can be verified on a
fresh machine. Also: repo name (§9 D1) and who creates the repo (§9 D10).

## 4. Migration sequence

1. **Inventory** (done — Section A). Classify code / config / docs / secrets /
   runtime state / data. Confirm nothing outside the goal directory and the run
   folders is part of the pipeline.
2. **Settle §3** — rescue/reconcile the scripts, create `requirements.txt`,
   decide the golden-master file (D8) and the repo name (D1).
3. **Create the private repo** on Peter's GitHub (Peter owns it). Switch on
   GitHub secret scanning + push protection **before** the first commit. Record
   the remote URL in the plan only — never a credential.
4. **`git init` in the goal directory; add `.gitignore`.** Commit `files/`,
   `crons/`, configs, docs. **Do not commit** `.env`, `hidden_files/`, run
   folders, caches, or `GOAL.md` (platform metadata — the repo README covers
   it). Verify with `git status` that no secret or data file is staged, then
   review the first push file-by-file.
5. **Push `main`.** Verify by cloning to a scratch directory on the VM and
   confirming the clone holds only code/config/docs.
6. **Set up the deploy machinery** — a persistent staging worktree location, the
   deploy procedure as a runbook in the repo, and a deploy log under
   `hidden_files/` (runtime state, not in the repo). The VM gets read access via
   a deploy key (SSH, read-only, single-repo) or a fine-grained PAT scoped to
   that one repo — never a personal password, never Peter's account token.
7. **First deploy — a no-op proof.** Deploy the current `main` (identical code)
   through the full procedure (§5): staging checkout → suite green → atomic
   swap → smoke check. This proves the mechanism without changing any
   behaviour. The next 5-minute sweep succeeding silently is the confirmation.
8. **Turn on version recording.** From the next pipeline run, the run manifest
   and the report footer carry engine version + deployed commit SHA (+ release
   tag if any), so any delivered board traces to the exact code that built it.
9. **Cut over.** From this point, all code changes go through branches →
   `dev` → `release/*` → `main` → deploy. Direct edits to the live tree stop.
   *Emergency exception:* a fix needed mid-run to unblock a delivery may be
   applied to the live tree *and* committed to the repo in the same hour, with
   the commit recorded in the run log. The exception must stay an exception.
10. **Verify the cutover.** The next three scheduled jobs (a sweep, the midday
    refresh or early pass, and the next 04:15 pipeline) all run clean on
    repo-deployed code; the pipeline's own suite gate is green; the manifest
    carries the SHA.
11. **Archive the old way.** Record that pre-repo history lives only in the
    VM's file timestamps and the dated run folders — there is no earlier git
    history to import, and none is needed.

The landing also carries two already-pending items: the Neural Engine cron
rewiring (the daily pipeline body still has story SHADOW, v3 Edge, 22
categories and the old REVIEW PASS 2) and the checklist semantics fix from
NE23 (the checker has no vocabulary for a legitimately empty or deliberately
skipped slip — 3-odds with no code, overnight skipped with KWTDBC standing).

## 5. How updates work after the move

**Branches:** `main` = live (only ever merged from `release/*` after the suite
is green); `dev` = integration for in-flight work; `feature/<name>` /
`fix/<name>` = one change per branch; `release/<name>` = short-lived, cut from
`dev` when ready, suite-green, merged to `main` and tagged. **Tags:** per
release (e.g. `neural-engine-2026-12-02`, `v4.1-checklist-keying`) — never per
day; the daily board is data, not a release.

**Deploy mechanism — staging worktree + test suite + atomic swap, run by a
A coding agent on the VM on Peter's approval of each release. Never an unattended
cron, never a plain `git pull` in the live tree** (a pull rewrites files one by
one; a 5-minute sweep importing a module mid-pull can load a half-new/half-old
mix and fail looking like a source outage). Steps: `git fetch` + worktree into
a separate directory → run the full suite there (green before anything moves)
→ atomic swap into the live tree (`rsync --delay-updates` or a symlink flip)
→ smoke check (`validate_board.py` against the latest run folder, read-only)
→ record the SHA in a deploy log under `hidden_files/` and in the next run's
manifest. The next scheduled job picks the new code up automatically.

**Deploy windows:** primary 07:00–11:30 WAT (after the 06:00 delivery and the
06:25 watcher, before the 12:00 midday refresh). **Never** 03:45–06:30 (pipeline
runs), 11:30–13:00 (midday refresh), or 21:30–22:45 (early pass + evening
watcher). The 5-minute jobs run through every window — the atomic swap is what
protects them. **Mid-run protection:** at run start the pipeline snapshots the
scripts it will execute from `files/` into that day's run folder and executes
those copies (already the practice; the migration makes it explicit and
mandatory, with the source SHA in the manifest) — a deploy mid-run cannot
change the code a running pipeline is executing. **Booking protection:** a
deploy is refused while any booking journal for today is open or a book script
is alive.

**Rollback (minutes, code only):** flip the live tree/symlink back to the
previous release, re-run the smoke check, report both SHAs in the main chat.
Rollback never touches run folders, booking journals, codes, `.env` or
`hidden_files/`. If a bad release already booked today's slips, those codes
stand; rollback fixes the code for the *next* run. There is no live database to
roll back — the archive is flat JSON per day, and a bad release's bad data is
fixed by re-running the affected step from the preserved raw responses, not by
restoring a backup. **GitHub outage cannot break a morning:** the pipeline
never pulls at run time; it runs from the local checkout.

## 6. Fork setup guide

Peter confirmed the plan includes a fork setup guide (README + setup guide +
bootstrap script) so a forker's agent can set up the agent layer. It lives in
the repo (private for now — §9 D2). Full text is drafted in the working files;
the shape is:

**README** — what G.O.A.T. is (daily agentic workflow, accuracy-first), what it
is not (not a web app, not a hosted service, no money ever staked), the daily
schedule, the engine (GOAT Neural Engine: v4 + story selector + Kaunitz screen
+ Goal Verifier), the 10-slip structure, and the rules that must never be
broken (SRL never; no Under picks ever; every fixture gets a selection; 40-leg
pipeline ceiling; codes only).

**Setup guide (for the forker's agent)** — prerequisites: a **VPS, not shared
hosting** (Python + real cron + persistent filesystem + outbound API calls with
custom headers); Ubuntu 22.04+, ≥2 vCPU, ≥4 GB RAM, ≥50 GB disk; **Python
3.12**; git, curl, cron; outbound HTTPS to Bookie, gismo, BetExplorer,
OddsPapi, Telegram; timezone Africa/Lagos. Eight steps: clone and lay out the
tree → Python environment (import scan first — no `requirements.txt` exists
yet) → `.env` from `.env.example` with the forker's own values → their own
Telegram bot via @BotFather (one token, one poller, one machine — a second
poller gives HTTP 409 and kills inbound) → Bookie transport notes (browser
User-Agent; curl with retries; E3 POST non-idempotent, retried only on curl
exit 6/7, max 3; journal discipline; share-code read-back for verification)
→ install the schedule from `crons/` (copy the bodies, don't paraphrase; the
gates are part of the crons) → first dry run, no booking (suite green,
`/tmp` ≥500 MB free) → first live board by hand, then leave the crons to run.
Verification checklist included. Hardest steps for a forker: getting the full
suite green on a fresh VPS (`/tmp` is a 512 MB tmpfs — a full `/tmp` looks
like a gate failure), the credential set (many independent accounts), and the
Bookie transport quirks.

**Bootstrap script outline** — automates pre-flight checks, directory layout,
dependency install (into a venv), env template, cron installation, and smoke
checks (suite + dry-run regen, non-zero exit on failure). **Never-do list:**
never write a real credential; never place a bet or call the E3 POST; never
auto-book without the gates; never `--force` a booking journal; never commit
`.env`; never silently skip a failed step.

**What a forker needs that is NOT in the repo:** their own Telegram bot token
+ chat id, OddsPapi key, The Odds API key, football-data key, API-Football
key (held only), Kaggle credentials, OpenWeather key, Apify token, mail/Slack
credentials — all their own accounts. No credential is stored for Bookie.

## 7. Secrets and archives

**Secrets (names only — no values anywhere in this plan):** 20 vars in
`.env.example`, all read through `goat_env.py`, `.env` chmod 600, never
committed. Three have **no safe provisioning path yet**: the **OddsPapi key**
(lives in the connector vault, cannot be read out — Peter must supply the
value, outstanding since 1 Dec); **`META_MODEL_API_KEY`** (secure-vault capture
pending from Peter — blocks only the Codex dev helper); **`GOAT_LLM_API_KEY`**
(no vendor/model chosen, no key exists — LLM eval paths are fail-closed stubs
without it). The move itself creates one new secret: the VM's read access to
the private repo — a deploy key (SSH, read-only, single-repo) or a fine-grained
PAT scoped to that one repo. Rotate if ever printed in a log.

**Archives:** run folders stay on the VM, out of the repo. **Retention: 90 days
of full run folders**, then prune to a compact scoring extract per day
(verdicts + outcomes + CLV rows, a few MB/day) and delete the bulky raw JSON —
the 30-day calibration window sits fully inside 90 days. No object storage in
v1 (revisit if disk passes 70%). Calibration reads history from the VM, not
the repo; the repo ships a small sample run so scoring code can be exercised
without history. **Weekly backup** of `daily-runs/` (rsync/tarball off the VM)
is adopted with the move — the calibration history is unregenerable. **The D3
results-database gap stays open:** retention is flat JSON, not a live queryable
database; the GitHub move does not fix that — it is a separate build if wanted
later.

## 8. Risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| R1 | A secret is committed in the first push | HIGH (highest) | `.gitignore` + pre-commit scan + push protection on before the first commit; first push reviewed file-by-file; revoke + rotate first if a leak ever happens |
| R2 | A deploy breaks the 06:00 delivery | HIGH | Tagged releases only; pipeline's own suite gate refuses a red suite; previous checkout kept for one-command rollback; never deploy on a live morning |
| R3 | The repo becomes the only copy of something the VM needs | MEDIUM | Inventory first (§3); one canonical copy in the repo; run-folder copies are frozen snapshots; `.env` backed up off-repo, encrypted, Peter holds it |
| R4 | A fork breaches Bookie terms (volume booking, reselling picks) | MEDIUM | Fork guide states personal use only; booking is the forker's own responsibility; paid distribution gated on written G.3 consent; no credentials or Peter data ship |
| R5 | Two copies of the code drift (live vs run-folder vs repo) | MEDIUM | One canonical location: the repo; live `files/` is a checkout; run-folder copies frozen; cron pre-flight checks the checkout is clean and on the expected tag |
| R6 | GitHub down / VM offline at 04:15 | LOW | Pipeline never pulls at run time; runs from the local checkout |
| R7 | Force-push / rebase accidents | LOW | Branch protection on `main`: no force-push, no direct push without a passing suite; VM only fast-forwards |
| R8 | Paid-model legal exposure travels with the repo | MEDIUM | Repo and fork guide carry the gate explicitly: the daily personal pipeline is the shipped system; the multi-user/paid layer is NOT launched and is gated on written consent + counsel opinion |

## 9. Decisions for Peter

| # | Decision | Recommendation | If he picks the other way |
|---|---|---|---|
| D1 | **Repo name** (private, under his account) | `goat-engine` — descriptive, no collision with the ORACLE-Agent repo, neutral if the fork guide ever goes public | Any name works; "oracle" risks confusion with ORACLE-Agent; "bookie" invites trademark attention |
| D2 | **Where the fork guide lives** | Inside the private repo for now; a separate public repo only if/when forkers are invited | A public repo is shareable but a second source of truth to sync, visible before the Bookie consent question is settled |
| D3 | **Archive retention** | 90 days full + compact scoring extract forever | Shorter saves disk but leaves no margin if the calibration window extends; longer needs object storage + a backup budget |
| D4 | **Licence** | None — all rights reserved, private repo | An open licence (e.g. MIT) lets anyone reuse the code commercially and weakens control over the paid model; it can be added later, not easily taken back |
| D5 | **Who may push / merge** | Peter owns the repo; a coding agent pushes/merges via the VM's deploy key on Peter's instruction; no other collaborators until he names them | Opening write access needs branch protection + review rules first (R7) |
| D6 | **Deploy rule** | Tagged releases only — the VM runs a known tag, cut after a green suite + dry-run | Tracking `main` is simpler but a bad merge can reach the VM before the suite gate catches it (R2) |
| D7 | **Weekly archive backup** | Adopt with the move — the calibration history is unregenerable | Skipping it saves a little setup; a VM disk loss wipes the whole scoring history and the 30-day calibration restarts from zero |
| D8 | **Golden-master `events.json` (176 MB)** | (Coordinator) **Git LFS** — smallest change, keeps the suite working on a fresh clone; watch the free LFS quotas | Trimmed fixture risks weakening the byte-for-byte test; external hosting adds a download step and a second store to maintain |
| D9 | **Dec-1 `builds/` (837 MB — holistic, multi-user, item1–8)** | Own repo for the multi-user codebase when it is ready; excluded from this plan | Folding it in bloats this repo with a different codebase (FastAPI + aiogram + Postgres) and its own gates |
| D10 | **Who creates the repo** | Peter creates it in the GitHub UI (one minute, he owns it outright); a coding agent wires the VM side | A coding agent via the connected GitHub account (ArchibongHQ) also works — Peter confirms which |

## Appendix — working files

The four drafted sections behind this plan (2 Dec 2026, in
`~/workspace/daily-runs/2026-12-02/github-plan/`):

- `section_a_inventory/inventory.md` — full inventory, the script-split finding,
  proposed repo tree and `.gitignore`.
- `section_b_migration/migration.md` — deploy mechanism, deploy windows,
  rollback, branching/versioning, numbered migration sequence.
- `section_c_fork/fork-guide.md` — README outline, 8-step setup guide,
  bootstrap script outline, what a forker needs that is not in the repo.
- `section_d_risks/risks-decisions.md` — secrets inventory, archive strategy,
  risk register, decisions D1–D7.

Reconciliations made while assembling: the repo keeps the **live layout**
(`files/` at the goal root) rather than a `src/` restructure, so cron paths
stay valid (resolves A's `src/` sketch against B's same-location decision);
`GOAL.md` stays out of the repo (platform metadata); the fork guide's archive
note is aligned to the 90-day rule (at least 30 days for a forker, 90
recommended).
