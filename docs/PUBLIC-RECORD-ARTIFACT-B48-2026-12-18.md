# Daily public record artifact, B48, 18 Dec 2026 WAT

Counts stand at DONE 37, BUILT 216, BLOCKED 20 as Peter stated them.
This is repo and localhost work with no publish step, so no count
moves. Item Q09, the claims and proof policy, stays BUILT. Live proof
of a public republish is still owed and the count for it is 0.

## What was missing

The website honesty feed and the app record page existed, but no
single dated artifact carried the whole public record: scored days
with misses, calibration by band, closing-line value by tier, the
flat 1 unit result, and one honest publishable verdict a person can
check before anything goes public.

## What now works

- files/public_record_artifact.py builds the artifact from
  daily-runs scores.json records only. Headline and closing-line
  numbers come from calibration_website_feed.build, so the artifact,
  the feed and the scorecard read the same numbers.
- The artifact shows wins and losses per day, stated confidence
  against hit rate with a 95 percent interval, calibration bands
  with resolved counts, closing-line value tiers apart, and the
  flat stake result. Each source day carries its sha256, and the
  artifact carries a fingerprint over its stable contents.
- The gate is the Q09 policy plus the feed bars: 30 scored days,
  30 decisive picks, 300 resolved in every printed bin, a printed
  interval, closing-line coverage at least 80 percent on the
  labelled close, every required field present, and no banned claim
  word in the rendered copy. Each failed bar is named as a reason.
- Building is not publishing. Published is always false, the CLI
  refuses a publish flag, and write refuses the public site folders.
- Morning scoring builds the dated JSON and markdown artifact into
  files/public-record after the feed, fail-open with a warning, so
  a broken artifact never blocks scoring or the board.

## Exact remaining gates

- A public republish still needs a human publish step on a surface
  a subscriber can open, checked from a phone, with the claims
  ledger check recorded against the exact copy. None of that ran.
- Until the bars pass, the record stays interim: no proven edge is
  claimed and the artifact says why, bar by bar.

## Proof commands

python3 -m unittest files.tests.test_public_record_artifact
python3 files/public_record_artifact.py ~/workspace/daily-runs /tmp/public-record-b48
