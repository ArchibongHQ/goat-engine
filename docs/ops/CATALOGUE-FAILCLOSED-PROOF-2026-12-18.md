# Route catalogue fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written.

Mapping: Q109 OpenAPI catalogue, ongoing 184, overall 226 in the
17 Dec 2026 mapping record. The labelled checklist is not in this
repo, so those two numbers were not rechecked against it here. This
slice stays in `app/beta-ops/src/catalogue.mjs` with a new test file.
The blocked A21 evaluators branch and its PR stay untouched.

## Gap found

`buildCatalogue` checked that method, path and summary were present.
It never checked the fence. A route with auth `admn`, auth missing,
method `FETCH`, a path with no leading slash, a blank summary, tier
`gold` or idempotent `yes` all built a catalogue that looked fine.
An admin path could carry public auth and still pass. Worst of all,
a route with path `__proto__` wrote its operation onto
`Object.prototype`, so every plain object in the process gained a
`get` property. A null route list crashed with a type error, and an
empty list built an empty catalogue with no complaint.

## Fix

In `app/beta-ops/src/catalogue.mjs`, every route is checked before
it enters the catalogue:

- The route list must be a non-empty list of objects.
- Method must be a known HTTP method in upper case.
- Path must be a plain absolute path, with real names inside any
  `{name}` template. No spaces, no query string, no double slash.
- Summary must be non-empty text.
- Auth must be public, user, admin or webhook. Admin paths must
  carry admin auth, webhook paths must carry webhook auth, and
  those two fences belong on those paths only.
- Tier must be null or a known tier, and a tier fences user routes
  only.
- Idempotent must be true or false.

Errors name the route number and the field. They never echo the
whole route back. No gate was weakened. The shipped routes build
the same catalogue as before: regenerating `openapi.json` leaves it
byte for byte unchanged, and the security scan still reports 30
OpenAPI paths.

## Proof

Six tests were written first in
`app/beta-ops/test/catalogue-failclosed.test.mjs` and seen red on
the old code, 1 of 6 passing. The prototype pollution was strong
enough to break a later test in the same process. After the fix the
new tests pass 6 of 6, the existing catalogue tests pass 3 of 3,
and the beta-ops suites pass 83 of 83 with
`node --test --test-concurrency=2`.

The security scan still exits 1 with four findings in files this
slice does not touch, and none in the catalogue. That red is a
pre-existing baseline, named here so nobody reads it as new.

## Still gated

The catalogue is a local contract. It does not prove the live admin
server serves it behind real auth, and it does not prove any listed
route is live. Those stay deploy steps. This slice only stops the
builder from calling a mistyped fence good. It claims no live proof.
