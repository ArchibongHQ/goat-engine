# Claims ledger check, B55, 18 Dec 2026 WAT

Counts stand at DONE 37, BUILT 216, BLOCKED 20 as Peter stated them.
This is repo and localhost work with no publish step, so no count
moves. Item Q09, the claims and proof policy, stays BUILT. Live proof
by a human publish step, checked on a phone, is still owed and the
count for it is 0.

## What was missing

B48 built the daily public record artifact and named the exact gate
left open: a human publish step with the claims ledger check recorded
against the exact copy. The older ledger in the app checked claim
fields the caller supplied. Nothing checked the words and numbers in
the copy itself against the public record and the website feed, so a
figure could be edited into copy after every other gate had passed.

## What now works

- files/claims_ledger.py checks exact copy against the B48 artifact
  and the calibration website feed. The feed must agree with the
  artifact on scored days, decisive picks, hit rate, stated
  confidence, closing-line value, coverage, as-of date, claim, status
  and target days. Copy cannot quote one surface against the other.
- The artifact must be unpublished, its Q09 gate must pass, and its
  fingerprint must recompute from its contents.
- Banned claim words refuse, profit language included. Every number
  in the copy, digits or spelled out, must trace to a number in the
  artifact or the feed. Hashes and timestamps are excluded from the
  traceable set, so a digit inside a fingerprint cannot license a
  figure. A date that is not in the record refuses.
- A performance figure must carry its context in the same copy. A
  hit rate needs the sample, the interval and the as-of date.
  Closing-line value needs its coverage. A return on stake needs the
  flat stake units. A cherry-picked number on its own refuses.
- Each check, allowed or refused, records on an append-only
  hash-chained ledger binding the exact copy hash, the artifact
  fingerprint and the feed hash. Edit the copy, the record or the
  feed and the verdict no longer binds. A tampered ledger refuses to
  verify and refuses new entries.
- Checking is not publishing. Published is always false, the CLI
  refuses a publish flag, and the ledger refuses the public site
  folders.

## Proof on the real record

Built from the scored records on disk on 18 Dec 2026, the artifact
shows 17 scored days, publishable false. The ledger check on its
exact rendered copy refused for the gate reasons alone: scored days
below 30, the smallest calibration bin below 300 resolved, and
closing-line coverage below the 80 percent bar. All 175 numbers in
the copy traced to the record or the feed, with no banned word and
no untraceable number. The refusal recorded as ledger entry 1 with
published false. The publish flag refused with exit code 2 and
recorded nothing.

## Exact remaining gates

- A public republish still needs a human publish step on a surface a
  subscriber can open, checked from a phone, with this ledger check
  recorded against the exact copy that ships. None of that ran.
- The ledger proves copy matches the record and feed it was checked
  against. It does not prove the record itself was built from true
  scores. The artifact source hashes and the scored records remain
  that proof, and the human step must build the artifact fresh.

## Proof commands

python3 -m unittest files.tests.test_claims_ledger
python3 files/claims_ledger.py COPY ARTIFACT_JSON FEED_JSON LEDGER_JSONL
