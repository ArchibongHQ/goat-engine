# Servy safety lane, live

Date: 20 Dec 2026, WAT. This lane is live wiring, not a trial
mode. Nothing here runs beside the real path as a test copy.
The code below is the path the daily jobs use.

## Worker sequencer

`files/worker_sequencer.py` owns the run lock, the atomic
heartbeat, the gate before booking, the heartbeat verdict and
the rerun once claim.

- `acquire` takes the run lock for one WAT date and prints the
  owner token. A second run for the same date is refused while
  the lease is alive. An expired lease may be taken over, and
  the old owner is recorded.
- `heartbeat` writes `heartbeat.json` by temp file and rename,
  so a reader never sees half a file.
- `gate` checks the QC result file. Missing QC, unreadable QC
  or a status that is not a pass writes a withheld heartbeat
  and exits 4. A pass writes `gate-receipt.json` bound to the
  QC file hash.
- `require-gate` is the booking guard. No receipt, a wrong
  date, a missing QC file or a changed QC file means booking
  is refused and the verdict is withheld. Zero codes mint.
- `refresh-gate` is the correction and delivery caller. Suite,
  checklist and release artefacts are rewritten during a
  correction, so the caller runs it after the final QC artefact
  is written and again at delivery. At delivery the caller passes
  `--ledger-receipt-hash` and `--board-hash`, plus
  `--withheld-delivered` only when the WITHHELD page was
  delivered. The command computes delivered only when the two
  hashes match and refuses a delivered heartbeat without that
  proof. It rebinds `gate-receipt.json` to the current QC hash
  and writes the heartbeat with that same hash. A failed current
  QC file withholds and never writes a delivered heartbeat.
- `verdict` records delivered only when the ledger receipt
  hash equals the board hash. A delivered WITHHELD page is
  withheld. Anything else is missing.
- `rerun-claim` allows one rerun per WAT date, claimed under a
  file lock. A second claim is refused.
- `renew` and `release` need the owner token.
- Restart is bounded. The supervisor backs off 5, 15, 45, 120
  and 300 seconds, stops at the cap of 5 restarts, and pages
  in the log. A clean run of 30 minutes resets the count.

Fail closed stays the rule. A failed gate or missing QC is
WITHHELD, never a pass and never a fallback board.

## Credential alarm

`files/credential_alarm.py` alarms through another channel when
a credential fails on one channel. The message names the
channel and the fault class only. No secret value is accepted,
printed or stored. The alarm counts as sent only when a
delivery receipt is recorded with `--record-receipt`. A failed
send stays unsent and may retry, because the sent mark is
written only on receipt. Secrets stay in the Secure Vault and
registered connectors. On a sign-in page that asks for a one
time code, pause and ask the owner to provide it.

## Settlement slot

`files/settlement_slot.py` is the 23:59 WAT write once slot,
with the 00:09 WAT retry for undecided legs only. A second
grade for a decided leg is refused and named. Void and
abandoned close as void. Postponed stays undecided for the
retry. Every run prints settled, skipped and not gradeable by
family. Leg identity is fixture, exact market name, specifier
and outcome. No stakes are placed. Scoring stays in flat
units.

## Closing sweep

`files/closing_sweep_state.py` persists captured and missed
fixtures on disk after each sweep tick. A restart re-derives
the same due set from the saved state. Duplicate ticks capture
once. A fixture whose window passes uncaptured keeps a named
missed reason. Coverage under 0.90 after a window passes is an
alarm with exit 2, never a silent pass.

## Cron wiring

The daily pipeline cron acquires the lock, heartbeats each
stage, gates before booking, refreshes the gate receipt after
any correction rewrites the QC artefact, records the delivery
verdict through that refresh and releases the lock. The nightly scorecard cron writes the settlement
slot. The morning scoring cron runs the undecided retry. The
closing sweep cron persists sweep state each tick. The
pipeline health cron reads the heartbeat verdict and claims
the one rerun for a missing board. Cron bodies reach the live
jobs through the saved cron sync, body only, with the enabled
state preserved.
