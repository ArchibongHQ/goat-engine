# Deploy bundle-scan fail-closed proof (D16, 18 Dec 2026)

Gap: `app/scripts/scan-client-bundle.mjs` is the Q56 deploy gate
that scans the client bundle the public app actually serves for
provider key shapes and placeholder secrets. It scanned whatever
map it was handed and called the result clean. An empty bundle, a
partial bundle with one asset, and a blank asset all reported ok
with zero problems, so a served asset that shrank or dropped out
of the bundle would pass the gate unscanned. A non-object bundle
or a non-text asset threw a raw type error instead of a refusal,
and extra CLI arguments were ignored while the gate printed ok.

Fix: the scan now requires the exact served set (page, service
worker, manifest, icon). A missing, blank, non-text or unknown
asset is a named problem, a non-object bundle refuses without
throwing, and the CLI refuses extra arguments with a usage line
and exit 2. The clean path is unchanged: the real served bundle
still scans ok with four assets, and a secret or placeholder in a
complete bundle still refuses. No buy, vendor, phone or deploy
step is involved. This is an offline gate only.

Proof: red first in
`app/public-app/test/deploy-bundle-scan-failclosed.test.mjs`,
where the empty, partial, blank and extra-argument cases passed
clean (5 tests, 2 pass, 3 fail). Then green with each refused and
the served bundle still clean. Status is BUILT until merged and
rerun on main. Counts stay 34 DONE, 219 BUILT, 20 BLOCKED of 273.
