# Architecture decision records

One file per decision, numbered in order, never reused. Each record
carries status, context, decision, consequences and a revisit trigger.
Technical trade-offs live here; product decisions stay in the product
documents. New records copy `0000-template.md` and take the next number.

Consolidated 17 Dec 2026: records that sat in three places with three
different ADR 0001s now live here renumbered 0001 to 0008. Old paths
carry a one-line pointer for one release, then the pointers go.

- [ADR 0001](0001-stack-pins.md): ADR 0001: Stack pins re-verified at scaffold (P1-05)
- [ADR 0002](0002-tunnel-over-headscale.md): Cloudflare Tunnel plus Access for admin
- [ADR 0003](0003-css-tokens-now-dtcg-later.md): ADR 0003 Tokens
- [ADR 0004](0004-pending-payment-never-error.md): ADR 0004 Pending payment
- [ADR 0005](0005-flags-fail-closed.md): ADR 0005 Flags fail closed
- [ADR 0006](0006-offline-last-report-only.md): ADR 0006 Offline scope
- [ADR 0007](0007-admin-placeholder-data.md): ADR 0007 Admin placeholder data
- [ADR 0008](0008-workers-edge-runtime-deferred.md): Edge workers deferred, single host first
