# CSP unsafe-inline removal proof, 18 Dec 2026

Items Q46 and Q56, refill L19, owner B26. Localhost proof only.
Public deploy proof stays a later gate, so the items stay BUILT
until headers are proven at the public edge. Count effect of this
merge alone: 0. It unblocks the DONE proof at deploy.

## What changed

- The running public app CSP allowed unsafe-inline for script and
  style because index.html carried one inline script block, one
  inline style block, 43 onclick attributes and 4 style attributes.
- The script now lives in same-origin /app.js and the style in
  /app.css, both served by server.mjs and listed in the OpenAPI
  route table. Buttons carry data-action and one delegated click
  listener in app.js dispatches to the same functions by name.
  The 4 style attributes became CSS classes.
- CSP is now script-src 'self' and style-src 'self', with no
  unsafe-inline token anywhere in the policy.
- The qqueue ai-security header set dropped its style unsafe-inline
  too, and its validator now flags unsafe-inline as unsafe.
- The client bundle secret scan now covers all 6 served assets
  (index.html, app.js, app.css, service-worker.js,
  manifest.webmanifest, icon.svg) and still fails closed on a
  missing, blank or unknown asset. The service worker shell caches
  /app.js and /app.css under cache version v2.
- One stale guest conversion sentence now states the proven
  wording: Betway conversion is refused and no Betway link is
  offered. The B22 wording test already banned the old sentence.

## Local proof

- Targeted tests pass: refill2, refill3-security (including a new
  test that pins no unsafe-inline on /, /health, /app.js, /app.css
  and no inline code in the served page), board-feed-refill,
  share-card, counsel-draft, trust-pages, first-run,
  deploy-bundle-scan, e2e-localhost, public-app,
  conversion-wording and p0-guards.
- Bundle scan: ok, assets 6, secrets 0, placeholders 0.
- Worktree server on localhost: /, /health, /app.js and /app.css
  return 200 with script-src 'self' and style-src 'self' and no
  unsafe-inline. The served page has 43 data-action buttons, 0
  onclick attributes and 0 style attributes.
- Known pre-existing break, not from this change: the qqueue
  ai-security test suite imports src/secrets-rotation.mjs, which
  is not in the repo at this base, so that suite cannot load. The
  headers module itself was checked directly: its policy has no
  unsafe-inline and its validator rejects a policy that has one.

## Left for deploy

- Prove the same headers on the public origin after deploy, with a
  real browser page load, before Q46 or Q56 moves to DONE.
