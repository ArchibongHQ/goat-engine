# Alert dispatcher fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the files held
by the A11 and A13 branches.

Mapping: ongoing 159, overall 199 (Q82 alerting).

## Gap found

The https guard in `app/qqueue/infra-obs/src/alerts.mjs` only ran when
channels came from env. A dispatcher built with a channels map sent a
secret webhook URL over plain http, because nothing checked that path.
A typo in a channel name, say `telegrm`, wired nothing and the record
showed no delivery and no failure, so the page that never left looked
like a quiet night. A bad timeout such as NaN turned every send into
`send_failed`, which points at the far end when the fault is local
config. A title or runbook that was an object, or only spaces, passed.
An ack name that was an object counted. The rows handed back shared
their arrays with the stored record, so a caller could push a channel
into `deliveredTo` and forge a delivery. A loopback drill on
`http://[::1]` was refused, because the hostname keeps its brackets.

## Fix

In `app/qqueue/infra-obs/src/alerts.mjs`:

- One channel URL check now runs on both wiring paths. It must be a
  string, parse as a URL, and ride https, with loopback http kept for
  the local drill, `[::1]` included. Errors name the variable or the
  channel, never the value.
- Unknown channel names, a channels value that is not an object, a
  timeout that is not a finite number above 0, and bad `fetchImpl`,
  `now` or `sinkPath` values all fail at wiring time.
- Title and runbook must be non-empty strings, detail must be a
  string, and an ack name must be a non-empty string.
- Rows returned by dispatch and list are copies, arrays included, so
  a caller cannot rewrite the stored record.

## Proof

One test was written first and seen red on the old code. The
infra-obs suites pass 40 of 40 with
`node --test --test-concurrency=2`, and the ops partials proof suite
that also builds a dispatcher passes 5 of 5. The local check script
still reports the honest blockers: host not provisioned, CI digests
not pinned, tunnel not approved, edge checklist open.

## Still gated

Wiring real channel URLs on the host and the first live page stay
deploy steps. Until then the dispatcher records locally and pages
nobody.
