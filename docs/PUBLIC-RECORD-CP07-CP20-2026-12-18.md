# Public scored record and calibration, 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-07 and CP-20 had scoring in the engine and a honesty feed for
the website, but the subscriber app had no public record page. A
visitor could not see settled picks, misses, hit rate against
claimed confidence, or calibration by band in the app.

## What now works on localhost

- GET /record and GET /api/record read the same daily-runs
  scores.json files the website honesty feed reads, headline
  selections only. Home nav links to the record.
- The page shows scored days against the 30 day target, wins and
  losses, hit rate against claimed confidence, and the flat 1 unit
  result with ROI, labelled singles equivalent.
- Calibration bands show claimed confidence, hit rate, gap and
  sample size per band. Scored days list misses beside wins, and
  the latest scored day lists its settled picks with grades.
- Before 30 scored days the claim stays interim: no proven edge
  yet. An empty or unreadable record says no scored day is
  published yet and invents nothing. Broken and ungraded days are
  skipped, labelled rows stay out, pick names are escaped, and the
  routes are public with nothing stored.

## Exact remaining gates

- Live proof needs the deployed app: the record opens on a surface
  a subscriber can open, checked from a phone, fed by the real
  daily-runs folder at deploy.
- Fitted calibration waits for about 30 scored days. Until then
  confidence stays interim judgement and the page says so.
- Picks frozen before kick off stay an engine duty. This page
  shows settled picks only and claims no freeze proof of its own.

## Proof commands

node --test app/public-app/test/public-record-cp07-cp20.test.mjs
node app/scripts/check-openapi.mjs
