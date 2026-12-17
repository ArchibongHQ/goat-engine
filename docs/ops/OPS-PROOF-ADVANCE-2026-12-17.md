# Ops proof advance, 17 Dec 2026 (WAT)

Owner: Peter Archibong (ArchibongHQ)

Scope: the 41 ops-proof items, non-payment only. This record advances
proof on localhost. It moves no checklist count. DONE still needs the
named live proof per item. Counts stay 274 total, DONE 30, ONGOING
215, PENDING 29 until live proof lands.

## 1. Checklist numbering reconciled

The labelled checklist numbers items 1 to 274 in file order. The
blocker report numbers only ONGOING items 1 to 215 in file order.
Same item, two numbers. That clash is now mapped in code:
`app/beta-ops/src/checklist-reconcile.mjs`, run as
`node app/beta-ops/scripts/checklist-reconcile.mjs <labelled file>`.
Run against the labelled checklist on 17 Dec 2026: total 274, DONE
30, ONGOING 215, PENDING 29, ok true, no duplicates, no gaps.
Ops-proof mapping, blocker number to overall number: 89 to 124 (Q07),
95 to 131 (Q14), 97 to 134 (Q17), 99 to 136 (Q19), 109 to 148 (Q31),
124 to 163 (Q46), 125 to 164 (Q47), 126 to 165 (Q48), 127 to 166
(Q49), 129 to 168 (Q51), 130 to 169 (Q52), 131 to 170 (Q53), 132 to
171 (Q54), 135 to 174 (Q57), 136 to 175 (Q58), 137 to 176 (Q59), 138
to 178 (Q61), 139 to 179 (Q62), 140 to 180 (Q63), 148 to 188 (Q71),
152 to 192 (Q75), 154 to 194 (Q77), 155 to 195 (Q78), 156 to 196
(Q79), 159 to 199 (Q82), 175 to 216 (Q99), 176 to 217 (Q100), 177 to
218 (Q101), 178 to 219 (Q102), 179 to 220 (Q103), 180 to 221 (Q104),
181 to 222 (Q105), 182 to 223 (Q106), 183 to 225 (Q108), 184 to 226
(Q109), 187 to 234 (Q117), 209 to 259 (27-point checklist), 210 to
260 (backup restore dated), 212 to 262 (incident pack rehearsed), 214
to 273 (launch claims), 215 to 274 (rollback rehearsed). Rule from
now: cite both numbers, for example ongoing 89, overall 124.

## 2. Security scan green, stale allowlist shrunk

The scan was red on main. Two causes, both fixed at the fixture, not
by widening the gate. One allowlist pin was stale after a fixture
edit; that fixture value is now fake-dominant, so the pin is deleted
and the file is scanned like any other. Allowlist entries fall from
6 to 5, each still hash-pinned with owner and expiry. One deploy
proof fixture carried a generic secret assignment; its value is now
fake-dominant. A real-looking key still flags, proven in test.
Result 17 Dec 2026: files 542, allowlisted 5, boundary files 62,
headers ok, OpenAPI paths 30, SBOM manifests 47, components 53,
exit 0. Touched fixture tests pass 18 of 18. Beta-ops tests pass 48
of 48. Full engine suite not run in this slice; that is named risk.

## 3. Synthetic restore drill, dated

`node app/beta-ops/scripts/backup-drill.mjs`, 17 Dec 2026 about
17:08 WAT: 500 synthetic rows, encrypted, deleted, restored to disk,
checksum match true, temp folder cleaned, fresh backup does not
alert, a 26 hour old backup alerts against the 25 hour bar. Scope in
plain words: local synthetic restore only. It is not a real
off-machine or database restore. Q07 and item ongoing 210 still need
the real restore at deploy, inside 30 days of beta exit.

## 4. DORA-lite and claims, measured only

Git floor, 17 Nov to 17 Dec 2026, local history: 1,836 commits, 560
merges, 405 pull-request merges, 2 reverts, 0 tags, 0 production
deploys. Merges are not deploys. Deploy frequency is 0 per week
until the first real deploy. Revert floor is 2 of 405 merged pull
requests, about 0.5 percent, before urgent fixes are counted. Lead
time, restore time and escaped defects print as not measured; no
number is invented. Calculator run:
`node app/beta-ops/scripts/dora-monthly.mjs` with deploys 0.

Claims checker run against the public website numbers on 17 Dec
2026, using `files/claims_policy.py`, whose 15 tests pass. Single-day
70.6 percent hit rate fails three bars: under 300 resolved per bin,
under 30 days, no confidence interval. Aggregate 71.3 percent hit
against 66.3 percent claimed fails as published: per-bin sample,
scored days and interval are not printed beside it. Mean CLV minus
0.11 percent at 17.5 percent coverage fails both CLV bars: coverage
under 80 percent and not labelled soft. Fix is copy or proof, an
owner call recorded in the earlier ops audit. No copy was changed in
this slice. Item ongoing 214 stays open until every public number
passes or comes down.

## 5. Watchdog and runbook drill, localhost

New semantic board watchdog in `app/beta-ops/src/watchdog.mjs`,
drilled by `node app/beta-ops/scripts/watchdog-drill.mjs` on 17 Dec
2026. Six synthetic cases pass: healthy board ok, missing board
Sev-2, stale board over 26 hours Sev-2, codeless board Sev-2, ledger
fingerprint mismatch Sev-2, thin board Sev-3 note and never padded.
No alert was sent. Live routing, the 06:30 WAT semantic check against
the real bundle, and external status stay gated on deploy. Runbook
steps are in `docs/ops-drills-runbook.md`.

## What remains exact

No ops-proof item moves to DONE on this evidence. Remaining live
proof per item is unchanged from the blocker report: real
off-machine restore, host secret store and canary, signing-key
custody, staging browser checks, repository settings, vendor
exports, measured SLO and DORA numbers after deploy, second incident
drill with live paging, external status page, and the claims copy
call. Payment items were out of scope and untouched.
