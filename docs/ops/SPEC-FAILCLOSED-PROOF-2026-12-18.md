# Spec gates fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the
observability file held by the A11 branch.

Mapping: ongoing 141 and 142, overall 181 and 182 (Q64 host spec,
Q65 CI images and release), ongoing 147 to 149, overall 187 to 189
(Q70 preview expiry, Q71 supply chain, Q72 edge checklist).

## Gap found

The spec validators in `app/qqueue/infra-obs/src/spec.mjs` passed
inputs they should refuse. An empty edge checklist read as fully
done, and so did a one-item fake list, so the Q72 beta gate could
wave through with none of its 13 items checked. Supply chain
evidence of the string "false" passed every Q71 gate, because a
non-empty string is truthy. A NaN preview TTL never expired, so a
Q70 preview could live forever. An empty CI image list passed, a
nameless image passed, and a release could roll back to the garbage
string "x" or ship the all-zero placeholder digest. A host spec
with no inboundPorts field crashed instead of reporting an error,
and string sizes like "99" coerced past the minimum checks.

## Fix

In `app/qqueue/infra-obs/src/spec.mjs`:

- The edge checklist requires all 13 required items present, done
  and owned. Missing items land in the open list by name.
- Supply chain evidence counts only as a true boolean. Anything
  else, null included, leaves the gate missing.
- Preview expiry refuses a TTL that is not a finite number above 0.
- CI images must be a non-empty list, each with a name and an image.
  A release digest and its rollback digest must both be real sha256
  digests, never the all-zero placeholder.
- Host sizes must be real numbers, inboundPorts must be a present
  empty list, and a missing spec reports an error instead of
  crashing.

## Proof

One test was written first and seen red on the old code. The
infra-obs suites pass 39 of 39 with
`node --test --test-concurrency=2`. The local check script still
reports the honest blockers: host not provisioned, CI digests not
pinned, tunnel not approved, edge checklist open.

## Still gated

These are local evaluator contracts. No host, registry, preview
environment or edge setting exists yet. Pinning real digests,
owning the edge items and wiring CI stay deploy steps, as named in
the Q64, Q65, Q70, Q71 and Q72 decision records.
