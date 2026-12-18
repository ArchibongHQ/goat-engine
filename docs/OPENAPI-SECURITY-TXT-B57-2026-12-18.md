# OpenAPI route table: security.txt (B57), 18 December 2026

Q101 security contact was built in B35. The server served
`GET /.well-known/security.txt`, but the route was missing from
the OpenAPI route table in `app/public-app/openapi.mjs`. The
first-run OpenAPI check caught it. That miss was pre-existing,
not new breakage from B35 serving code.

## Change

One route table row, public, GET only. The served file did not
change. Its contact stays an honest placeholder on
example.invalid until the real domain is bought and a monitored
mailbox exists. Replace it before public deploy, as the file
itself says.

## Proof

Before: `node app/scripts/check-openapi.mjs` failed with
"server route /.well-known/security.txt missing from OpenAPI
table". After: the same check passes with drift 0, and the B35
security.txt tests also assert the route table row, the built
OpenAPI path with public auth, and an empty drift list.

Built locally only. Live proof needs a public deploy, which has
not happened, so no count moves on the strict ledger.
