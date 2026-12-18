# Security headers fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written.

Mapping: ongoing 134, overall 173 (Q56 security headers and
no-secrets CI). The in-flight A11, A13, A18, A19 and A21 branches
and the deploy branches touch other files, so this slice stays in
`app/beta-ops/src/security-headers.mjs` with a new test file. The
A20 scorecard worktree was left alone.

## Gap found

`validateHeaders` checked that headers were present, not that they
were strong. A set with `X-Content-Type-Options: sniff`,
`Referrer-Policy: unsafe-url`, opener policy `unsafe-none`,
`Permissions-Policy: camera=*` and HSTS `max-age=0` passed with no
problems. The CSP check was three substring tests, so
`script-src 'unsafe-eval' https://evil.example` passed as long as
frame-ancestors was present, and a weak first copy of a directive
could hide behind a good second copy even though browsers honour
the first. `validateHeaders(null)` crashed instead of reporting.
`securityHeaders` put the nonce into the CSP unchecked, so a nonce
with a quote and a semicolon could add its own directives, and a
nonce with line breaks could split the header.

## Fix

In `app/beta-ops/src/security-headers.mjs`:

- The nonce must be a non-empty base64-style token. Anything else
  throws before a header is built.
- Bad input shape (null, a list, a string, a non-string value)
  reports problems. It never crashes and never passes.
- Headers with one right answer must match it: nosniff,
  strict-origin-when-cross-origin, and same-origin for both
  cross-origin policies.
- Permissions-Policy must deny camera, microphone, geolocation and
  payment with an empty allowlist each.
- HSTS must carry a max-age of at least one year and
  includeSubDomains.
- The CSP is parsed directive by directive against an allowlist.
  Every required directive must be present, repeats fail, and any
  source outside the allowlist fails, including hosts, schemes,
  wildcards and unsafe tokens. Nonce and hash tokens stay allowed
  for scripts and styles. The shipped CSP gains
  `object-src 'none'`.

No gate was weakened. Honest headers keep passing, which the tests
pin beside the weak ones, including lower-case header names.

## Proof

Five tests were written first in
`app/beta-ops/test/headers-failclosed.test.mjs` and seen red on the
old code, 1 of 5 passing. After the fix they pass 5 of 5, the
existing header tests pass 3 of 3, and the beta-ops suites pass 77
of 77 with `node --test --test-concurrency=2`.

The security scan still exits 1 with the same findings in files
this slice does not touch, and it prints headers ok true. That red
is a pre-existing baseline, named here so nobody reads it as new.

## Still gated

Headers at the real edge, the first live deploy check and the
public app inline handler cleanup stay deploy steps. This slice
only stops the local validator from calling weak headers good. It
claims no live proof.
