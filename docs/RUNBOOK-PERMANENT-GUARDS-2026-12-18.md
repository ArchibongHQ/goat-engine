# Permanent guards runbook, 18 Dec 2026

Rules from the DeepSeek audit fix day. Each rule names the failure it
stops. Process rules live here because no code gate can enforce them.

## Freeze means every chat

When the user freezes other work to finish one task, the freeze covers
every chat, every scheduled job that competes for CPU, and new orders
started in other chats. Flag the conflict in the chat where the new
order arrives and hold it. Only a lift in the main chat lifts it.
Failure stopped: dashboard build work ran at over 120 percent CPU
during the audit freeze because the freeze list named only two chats.

## Parallel owners, one coordinator

A multi-part fix gets one owner per slice from the start, with disjoint
files and one coordinator who alone owns booking, delivery and the run
folder. A single coordinator doing every slice serially is a bottleneck
and a single point of stall. Refill the pool as slices finish.
Failure stopped: after the merge, one coordinator alone held rerun,
refresh diagnosis, preflight, suite proof and delivery prep.

## Progress file is a milestone log, not a diary

The coordinator updates the progress file at every milestone and at
least every 15 minutes while work runs, with done, ongoing owner,
pending, blocker and next step. A stale progress file is reported as a
finding in the next status update, with its age.
Failure stopped: progress file sat unchanged for 48 minutes while the
coordinator was active, so status checks could not prove movement.

## No orphan CPU

Every long search, build or test run gets a timeout and an owner.
Before reporting CPU pressure, list top processes. Kill orphan
searches with no living owner and record the kill. Never leave a
full-tree search running after its question is answered.
Failure stopped: an orphan text search ran 91 minutes at 32 percent
CPU beside the audit work.

## Checkout drift is a defect

After every merge, fast-forward the local main checkout to origin and
sync changed files to the live tree, hash checked, in the same slice.
Merged, live and checkout-synced are three separate states. Report
each one. Never report merged as live.
Failure stopped: local main sat behind origin through three merges
while live sync was claimed from another tree.

## Stale evidence never gates

A gate record must prove it describes the current board: fingerprint
for checklists, run-date stamp for preflight logs, snapshot age for
odds. Stale evidence is labelled stale and re-run fresh. It never
creates a current withheld, pass or booking decision.
Failure stopped: a withheld record generated from the previous
evening preflight log named drifts already fixed.

## Refresh recovery, never blind rerun

Odds refresh failures cool the queue, log the cause, and recover
pending legs only at a slow pace. A full rerun that refetches fresh
legs, strips stamps and burns rate budget is forbidden after a
rate-limit failure. Progress lines print during the run so a working
refresh never looks stuck.
Failure stopped: three refresh attempts left 92 legs pending because
each rerun restarted the rate-limit cycle.
