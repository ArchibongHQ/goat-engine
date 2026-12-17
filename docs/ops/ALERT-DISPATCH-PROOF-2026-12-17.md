# Alert dispatch proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. Claimed after PR #603, outside
the running board, rebook, rate limit and graceful shutdown slices.

Mapping: ongoing 159, overall 199 (Q82 alerting).

## Gap found

The Q82 dispatcher sent channels one after another with no timeout.
One hung phone webhook would hold the Telegram send, the sink row and
the caller for as long as the far end stayed silent. A channel that
answered 503 looked the same as one that was never wired. Channel
URLs from env were accepted as written, so an http typo would send a
secret URL in clear text. An ack with no name counted, and a second
ack quietly replaced the first.

## Fix

In `app/qqueue/infra-obs/src/alerts.mjs`:

- Channels send side by side, each with a 5 second timeout
  (`timeoutMs` can set it in a drill).
- The record carries `failures` with channel and reason only:
  `timeout`, `http_503`, `send_failed`. The secret URL never enters
  the record or the sink row.
- `channelsFromEnv` refuses a malformed URL and any non-https URL,
  loopback http excepted for the local drill. The error names the
  variable, never the value.
- Ack needs a name. The first ack stands; a second returns
  `already_acked` with the first name and time.

## Proof

Tests were written first and seen red on the old code.
`node --test --test-concurrency=2` on the alerts, ops and
observability suites passes 15 of 15. The hung channel case uses a
30ms timeout: Telegram lands, phone records a timeout failure, the
sink holds one row, and the synthetic secret in the phone URL appears
nowhere in the record.

## Still gated

Wiring real channel URLs on the host and the first live page stay
deploy steps, as named in OPS-PARTIALS-2026-12-17.md. Until then the
dispatcher records locally and pages nobody.
