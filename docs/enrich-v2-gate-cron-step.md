# Pipeline cron gate step — draft patch (NOT applied)

Slice: cap-gate (enrich-v2 fix package, 6 Dec 2026). This file is the draft
text for the coordinator to paste into the `daily-oracle-pipeline` cron
body. This slice does NOT edit the cron — the edit lands with the gate.

Target file (read-only here):
`~/workspace/goals/daily-oracle-report-pipeline/crons/daily/daily-oracle-pipeline__daily@02:00:00.md`

## Where it goes

Between the "odds repair pass + enrich re-run" slot and "analysis" in the
SCHEDULE paragraph and in the Pipeline numbered steps (currently step 5 is
scoring and step 6 is analysis; the gate sits immediately before analysis,
after the repair slot).

Current 02:00 schedule times: repair + enrich re-run 04:15–04:35, gate
04:35, analysis 04:35–05:05.
Moved 01:00 schedule times (slice 5, lands last): repair 03:15–03:35,
gate 03:35, analysis 03:35–04:05.

## Patch text (SCHEDULE paragraph)

Insert after "odds repair pass + enrich re-run 04:15–04:35" (02:00
schedule; 03:15–03:35 in the moved 01:00 schedule):

> v2 enrichment gate 04:35 (03:35 in the moved 01:00 schedule):
> `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/gate_enrichment_v2.py --run-dir <run folder> --date <today's date>`
> — analysis must NOT start unless the gate exits 0. The gate checks
> enrichment_v2.json exists, parses, and its fixture set equals
> events.json; coverage_v2.json is fresh (coverage date == run date
> and generated_at_utc inside the run window in WAT -- run date or
> next day, no later than next-day 12:00 WAT, <= 12 h old) and
> complete (timelines >= 99.5% parsed-with-data, stats >= 99.9%,
> >= 99% of fixtures have both stats and timeline data). On
> failure it exits 1, writes GATE-BLOCKED-V2 in the run folder (distinct
> from the odds gate's GATE-BLOCKED) and prints a one-line alert naming
> the failing check. Repair: ONE cache-resume re-run of enrich_v2.py,
> then re-run the gate; if still blocked, emit WITHHELD
> (emit_withheld.py) — do not analyse, do not book. No override.

## Patch text (Pipeline numbered steps)

Insert as a new step immediately before the analysis step (step 6):

> 5b. V2 ENRICHMENT GATE (blocks analysis, never enrichment): run
> `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/gate_enrichment_v2.py --run-dir <run folder> --date <today's date>`
> (the script lives in the goal files dir once landed; it takes the run
> folder from --run-dir or $GOAT_RUN_DIR). Exit 0 = enrichment is
> complete, proceed to analysis. Exit 1 = BLOCKED: a GATE-BLOCKED-V2
> marker file and a gate_enrichment_v2_<date>.json record are in the run
> folder naming the failing check — do NOT start analysis. Repair once:
> re-run enrich_v2.py in the run folder (cache-resume, 120-minute cap —
> it only fetches what is missing, so the re-run is minutes, not a full
> run), then re-run the gate; a passing re-run removes the marker. If the
> gate is still blocked after the one re-run, emit WITHHELD
> (`python3 ~/workspace/goals/daily-oracle-report-pipeline/files/emit_withheld.py <run folder>`)
> and stop — no analysis, no booking from this enrichment. There is no
> override flag: a non-zero gate exit always stops analysis. Do not
> confuse GATE-BLOCKED-V2 with the odds gate's GATE-BLOCKED (different
> block, different file, different fix).

## Notes for the coordinator

- The gate script's eventual home is the live files dir
  (`~/workspace/goals/daily-oracle-report-pipeline/files/`); the cron
  command above assumes that landing. Until it lands, the command must
  point at the staging copy — do not paste the step before the script is
  in place.
- The 120-minute Stage 4 cap is a ceiling on one enrich run, not a slot:
  the repair re-run is a cache-resume run sized to fit the 20-minute
  repair slot. Full reconciliation is in REPORT.md in this staging dir.
- The gate never touches verdicts, slips, codes, booking, or MEMORY.md.
  It only reads events.json / enrichment_v2.json / coverage_v2.json and
  writes GATE-BLOCKED-V2 + gate_enrichment_v2_<date>.json in the run
  folder (and removes a stale marker on a passing re-run).
