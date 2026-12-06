# Fix plan: the v2 enrichment must never go missing again

Date: 6 Dec 2026. Peter's instruction (06:30 WAT): the v2 match data are very important to analysis accuracy, the run must go back and fill them, and this must not happen again.

## What happened, in plain English

The v2 enrichment fetches the match data the analysis needs: 4,679 match-statistics records and 9,019 timelines for the day's fixtures. It fetches them one after another, in a single line, with no parallel workers.

The pipeline gives that job exactly 60 minutes. On 5 Dec it finished (just). On 6 Dec it started late, at 05:03, because four VM restarts had eaten the morning. In its hour it only reached about 600 of 9,019 timelines, so the pipeline killed it and moved on.

The pipeline then carried on towards analysis without the v2 data. Nothing stopped it. That is the gap: there was no rule that says "do not analyse without the v2 data".

The recovery is already running: a fresh enrich_v2.py started at 06:18. It reuses the cache, so all 4,679 match-statistics were instant hits and it is now fetching only the missing timelines (1,400 of 9,019 at 06:30, about 94 a minute). The coordinator has been told to hold analysis until enrichment_v2.json exists.

## The fix: four parts, all needed

1. **Fetch in parallel.** Split the timelines and match-statistics across 4–8 workers at once, keeping the same rate-limit retries. This is the big win: about 95 minutes becomes about 20–25 minutes. Test on a staging run first, then land it.
2. **Pre-fetch in the 22:00 prep.** The prep already lists the day's fixtures (647 on 6 Dec). Have it fetch the v2 data for those fixtures during the 22:00–02:00 window, when there is spare time. The 02:00 run then only fetches the few late-listed fixtures. This moves the heavy work out of the tight 02:00–06:00 window.
3. **Raise the timeout and keep the resume.** Raise the Stage 4 cap from 60 minutes to 120 minutes, and keep the cache-resume that is already proven today (the re-run reused all 4,679 match-statistics from cache). A timeout must never silently drop the data.
4. **Add a hard gate before analysis.** Analysis must not start unless enrichment_v2.json exists and is complete. If it is missing, the run stops and alerts. It never silently builds a board on v1 data alone. This is the rule that would have caught today.

## Start time: yes, move it to 01:00 — as part of this package

Moving the start alone would NOT have fixed today. A job that needs 95 minutes will still hit a 60-minute cap, just an hour earlier. The cap and the single-threaded fetch are the real problem.

But once the four fixes above land, moving the start from 02:00 to 01:00 is still worth doing: it gives the run 5 hours instead of 4, so a VM restart or a slow fetch does not eat the whole buffer.

Condition: the 22:00 prep must finish its heavy work by about 00:45, so the 01:00 run does not fight it for the same SportyBet rate limit. The pre-fetch (fix 2) is part of the prep, so this is sequenced: pre-fetch first, then move the start.

Recommendation: approve the move to 01:00 as part of this package, effective the night the parallel fetcher and pre-fetch land — not tonight.

## Today's run

The v2 re-run is filling the data now. Expected: enrichment done around 08:00, board around 09:30 (estimate). The board will be late but complete, with the full v2 data included.

## Verification

After the fixes land: run a full staging replay on the 6 Dec data, confirm enrichment_v2.json completes in under 30 minutes, confirm the gate blocks analysis when the file is missing, then the next daily run uses the new code. Timings reported to Peter.
