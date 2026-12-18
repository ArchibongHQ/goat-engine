# Cache identity (CP-37), 18 December 2026

The conversion cache key held the code, source, target and market
set. Two slips with the same code and the same markets shared one
entry, even when the fixtures, specifiers or selections differed.
The second user got the first slip back as a cache hit.

The key in `app/conversion/src/ops.js` now also holds every leg
identity: fixture, market, specifier, selection and outcome, plus
the leg count. Leg order still does not matter. Fields are JSON
encoded, so delimiter text inside a field cannot make two keys
collide.

The cache also fails closed on bad wiring. A bad time to live, a
bad entry bound or a clock that is not a function throws at wiring
time. An entry stamped in the future is dropped, not served with a
negative odds age. Only a complete result is stored, so a failed
or partial conversion is retried for real.

Quota and credit behaviour did not change in this slice.

Proof: `app/conversion/test/cache-identity-cp37.test.js`, 5 tests,
seen red 0 of 5 before the fix. The neighbouring ops suite passes
with it. Live proof is still owed, so CP-37 stays built, not done.
