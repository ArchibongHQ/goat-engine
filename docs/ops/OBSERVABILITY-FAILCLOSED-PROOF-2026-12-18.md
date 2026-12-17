# Observability fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. Claimed after PR #621, outside
its watchdog and recovery files, and outside the running slip view,
board enrichment and deploy resource bounds slices.

Mapping: ongoing 155, 156 and 159, overall 195, 196 and 199
(Q78 tracing, Q79 LLM observability, Q82 game days), plus Q80 SLOs,
Q81 status page and Q83 FinOps in the same evaluator file.

## Gap found

The observability evaluators read bad inputs as good news. A NaN LLM
cost gave costCapBreached false, and a negative cost could offset real
spend under the cap. An SLO with 200 good events out of 100 total read
as met with a full error budget. A status report naming only the web
component read as operational overall, so four silent components
looked healthy. A game day last run in the year 2999, or on an
unreadable date, read as not due. NaN or negative FinOps spend raised
no alert, and spend under a mistyped category vanished from the
report. Tracing accepted the invalid ff version and all-zero ids,
spans could end before they started, and a secret nested inside an
attribute object survived redaction.

## Fix

In `app/qqueue/infra-obs/src/observability.mjs`:

- Token counts must be non-negative integers. Latency, cost, the
  daily cap, spend and caps must be non-negative numbers. A bad value
  throws and names the field, in the record builder and again in the
  summary, so records built elsewhere cannot slip past.
- An SLO target must sit in (0, 1], counts must be whole numbers,
  and good must not exceed total.
- A status component nobody reported is filled in as unknown, so a
  partial report can no longer read as operational. A duplicate
  component is refused instead of letting the last word win quietly.
- An unreadable or future game day date means the drill is due. An
  unreadable now time throws.
- FinOps refuses unknown spend categories, bad month lengths and a
  non-positive subscriber count. A zero cap with zero spend no longer
  alerts.
- Traceparent parsing refuses version ff and all-zero ids. Spans
  refuse zero ids, a malformed parent, negative times and an end
  before the start. Secret-looking attribute keys are redacted at
  any depth, and session, bearer, credential and private key names
  joined the redaction list.

## Proof

Three tests were written first and seen red on the old code. The
observability suite passes 9 of 9 with
`node --test --test-concurrency=2`. Wider suite results and the
local gate proof are pasted in the pull request.

## Still gated

These are local evaluator contracts. No live collector, status host,
alert channel or billing feed runs them yet. First live page, first
hosted status page and real vendor caps stay deploy steps, as named
in the Q78 to Q83 decision records.
