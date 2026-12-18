# Deploy phone-ready fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written. This
slice touches only the phone-ready check, one new test file, the
deploy notes line and this record. It avoids the compose and
Dockerfile lines held by the blocked D6, D7 and D8 branches, which
were not retried, and it leaves the inflight margin work alone.

Mapping: DEPLOY65 deploy shape items, under BUILT until buy day.
This is the D10 refill after the D9 validator slice in PR #637.

## Gap found

`deploy/phone-ready-check.mjs` is the buy-day proof that the public
page serves on a phone. It checked the body, not the answer. Each
of these passed with exit 0 on the old code:

- Health answering 500 with an ok true body, or ok as the string
  yes. The exit line never included the health check at all.
- A 404 or 500 home page carrying viewport and charset text, and
  a redirect followed in silence to some other page.
- Viewport and charset words inside an HTML comment, with no meta
  tag on the page.
- A base URL with a credential in it, which the fetch error then
  echoed back into the log.
- A hung server. The check waited with no time bound, so buy day
  proof could hang instead of failing.

## Fix

In `deploy/phone-ready-check.mjs` only:

- The base URL must be http or https with no credential, query or
  fragment. A trailing slash still works. The URL is never echoed.
- Health and home must each answer a direct 200. Redirects are
  refused, health must answer JSON with ok exactly true, and the
  home page must answer HTML.
- Viewport must sit in a real meta tag. Charset must sit in a
  meta tag too.
- Each fetch has a time bound, 10 seconds by default, settable
  with PHONE_READY_TIMEOUT_MS for tests. A hung server fails.

## Proof

One test file was written first and seen red on the old code:
`app/public-app/test/deploy-phone-ready-failclosed.test.mjs`,
4 tests. A healthy stub page passes, each sick answer above is
refused, and a hung health answer times out. The check also ran
against the live localhost app on 8788 after the supervisor
restart and passed: health ok, viewport and charset present,
45,441 bytes.

## Still gated

Buy word for the domain and host, the Docker build on the server,
public TLS, DNS, the real phone check and public webhooks stay
buy-day steps. This proof only hardens the local gate that reads
the page before that day.
