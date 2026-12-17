# Deploy vendor timeout proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gap found and fixed

The graceful shutdown slice drains in-flight requests for up to
8 seconds, but the vendor calls inside those requests had no time
bound at all. The shared vendor call in app/public-app/vendors.mjs,
the Sentry envelope fetch and the R2 signed fetch passed no abort
signal. The Paystack and Bachs provider calls in
app/payments/payments.mjs passed none either, and a network failure
on initialize threw instead of returning the failure shape. Clerk
JWKS and the alert dispatch already carried timeouts, which made
the gap easy to miss.

A vendor that accepts the connection and never answers would hold
the request open until the drain deadline force-closed it, or
forever in normal running. A hung rate limiter would stall every
chat request behind it. A hung Paystack verify would stall the
pending checkout poller batch behind one reference.

## Fix

- Every vendor call carries AbortSignal.timeout. Budgets: 10
  seconds default, 5 seconds for the Upstash limiter and Sentry
  capture on the request path, 15 seconds for R2 and for the
  payment provider calls, 60 seconds for Gemini and DeepSeek
  generation, under the 70 seconds the helper route already allows.
- A timeout lands in the existing fail-closed shapes. The limiter
  denies, email reports not queued, Sentry reports not captured,
  R2 reports not stored, Gemini falls back to DeepSeek, and with no
  fallback the chat caller gets the same vendor error it already
  handles. No new success shape was invented.
- Payment initialize now catches a network failure or timeout and
  returns provider_initialize_failed. No checkout is committed, so
  a provider transaction created behind a lost answer holds a
  reference nobody was shown and grants nothing. Verify returns
  unknown, the checkout stays pending, and the next poll retries.
- The budgets are injectable for tests only. Production passes
  nothing and gets the defaults. No new env name was added.

## Proof

node --test app/public-app/test/deploy-vendor-timeout.test.mjs

5 tests, each with a hanging fetch fake that honours the abort
signal the way real fetch does. Before the fix all five hung past
the 2 second race bound. After: hung Resend and Upstash fail
closed with the signal present, hung Sentry and R2 fail closed,
hung Gemini falls back to DeepSeek and settles with no fallback,
hung Paystack initialize commits no checkout, and hung verify
leaves the checkout pending with nothing granted.

Neighbouring suites stay green: vendors, vendor-proof, deploy
proof, deploy vendor offline, staging contract, graceful shutdown,
auth payments db, money path contract and paystack helper, 49
tests.

## Item mapping, all stay BUILT

Paystack items 17, 80, 102, 103, 111, 192: initialize and verify
are bounded and fail closed offline. Gemini and DeepSeek items 22,
87, 88, 200, 201: a hung primary reaches the fallback. Email items
85, 108, 110, 194, R2 items 121, 191, Sentry items 134, 196 and
Upstash item 195: each adapter settles in bounded time. Deploy
items under Q07, Q37, Q40, Q65 and Q75: a redeploy drain no longer
waits on a vendor that will never answer. No item moves: each
still needs its live vendor proof on the bought host.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build
and a real container stop on the server, since this VM has no
Docker. Public TLS, DNS, real phone proof, Paystack and Telegram
webhooks on the public URL. Vendor keys and reconnects through
Secure Vault for the production flip. The injected second naira
rail owns its own calls and is not bounded here; it stays gated
until a rail is pre-qualified. Each blocker holds its items in
BUILT.
