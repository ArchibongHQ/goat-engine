# Backup drill fail-closed proof (A31, 18 Dec 2026)

Gap: `app/beta-ops/scripts/backup-drill.mjs` is the Q07, Q40 and
Q75 local restore drill. Its exit code read only the drill result,
while the evidence it printed was decoration. A checksum mismatch,
a restore that never reached disk, or a freshness check that stayed
quiet on a stale backup could print beside ok true and still exit
0. The temp dir cleaned flag was hardcoded true and never checked,
so restored plaintext left in tmp would still report clean. Extra
CLI arguments were ignored, so a mistyped invocation passed. And a
drill that threw left a stack trace instead of a plain failure.

Fix: a verdict now judges the whole evidence object. The label,
row count, checksum, digest shape, restore on disk, measured RTO,
verified temp cleanup, both freshness expectations and a fresh,
parseable drill date must all agree, or the verdict names each
problem and the process exits 1. The printed ok is the verdict, so
it cannot contradict the evidence under it. Temp cleanup is
verified after removal, and the restore path is checked on disk
before cleanup. Extra arguments refuse with a usage line and exit
2. A thrown drill exits 1 with one plain line, after cleanup. The
clean path is unchanged: the real local drill still passes. No
buy, vendor, phone or deploy step is involved. This is a local
synthetic drill only, not a real R2 or database restore.

Proof: red first in
`app/beta-ops/test/backup-drill-failclosed.test.mjs`, where the
verdict export did not exist and a bogus argument exited 0. Then
green (5 tests, 5 pass), and the CLI still exits 0 on the real
drill while a bogus argument exits 2. Status is BUILT until merged
and rerun on main. Counts stay 34 DONE, 219 BUILT, 20 BLOCKED of
273.
