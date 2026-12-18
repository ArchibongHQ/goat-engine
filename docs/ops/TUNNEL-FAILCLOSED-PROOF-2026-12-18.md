# Tunnel decision fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the files held
by the A11 and A13 branches, and its tests sit in a new file so the
shared spec test file stays untouched.

Mapping: built 142, overall 182 (Q66 tunnel decision), checked with
the checklist reconcile script after merge. Q66 was the
last Q64 to Q83 item with no fail-closed slice merged. Q69 sits on the
A13 branch and Q78 to Q83 sit on the A11 branch. Both stay untouched
here, as ordered.

## Gap found

The tunnel record in `app/qqueue/infra-obs/src/spec.mjs` was a plain
mutable object, and `betaBlockers()` read it directly. Any caller
could set the status to approved and the token to any string, and
both Q66 blockers vanished with no approval given. The public
hostname placeholder was never named as a blocker at all, so that
gate was invisible. Nothing checked the record's shape either. A
choice of open inbound ports, an unknown status, a real token pasted
into the repo, or a hostname with a scheme and path all passed,
because the only tests were "not approved" and "token is the
placeholder".

## Fix

In `app/qqueue/infra-obs/src/spec.mjs`:

- The tunnel decision record and its lists are frozen. A caller can
  no longer approve the tunnel in place.
- A new `validateTunnelDecision()` refuses a missing record, an
  unknown status, and any choice that drops tunnel plus access. The
  token must stay the placeholder in the repo. A real value is
  refused and never echoed back in the error. The hostname must be a
  bare public hostname, with no scheme, port, path or `.local` name.
- `betaBlockers()` now runs that validator. Invalid records land in
  the blocker list by name, and the hostname placeholder is named as
  its own blocker.

In `app/qqueue/infra-obs/scripts/check.mjs`, the local check prints
the Q66 line and exits non-zero if the record is invalid.

## Proof

Three tests were written first in
`app/qqueue/infra-obs/test/tunnel-failclosed.test.mjs` and seen red
on the old code. The infra-obs suites then pass 50 of 50 with
`node --test --test-concurrency=2`. The check script still reports
the honest blockers: host not provisioned, CI digests not pinned,
tunnel not approved, tunnel token not in Secure Vault, tunnel
hostname not set, edge checklist open.

## Still gated

Approval of the tunnel choice, the hostname and the token in Secure
Vault stay owner steps. Until then this check judges plain data only
and claims no live proof.
