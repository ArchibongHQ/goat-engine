# Vendor47 offline proof, 17 Dec 2026 WAT

Counts do not move on offline proof. DONE stays 30, BUILT stays 215, BLOCKED stays 29.
DONE means live-proven. This slice proves every adapter behaviour that can be proven
without a vendor account, a reconnect, a domain, spend or a deploy, and names the
exact remaining gate per item. Reconnect is named only for Clerk and Neon, where the
stored credential was wrong when called live.

## What is now proven offline

- Env validation: partial, malformed, live-money and helper-route config named by
  vendor and code only, never by value. Production requires every launch vendor.
- Fail closed: partial or malformed config and production-missing config return
  vendor-error with zero network for auth, database, payments, email, cache,
  errors, storage, analytics and AI. A rate limiter that cannot count denies.
- Resend send shape with a real sender required, Upstash INCR and EXPIRE pipeline,
  Sentry envelope with personal data and secret-shaped fields redacted, Umami
  consent gate and send shape, DeepSeek fallback with system and prompt stripped
  and a route log that holds no text.
- R2 SigV4 signed put and get round trip against a fake store. The backup route
  to R2 was already proven live; the bundle bucket round trip is the remaining gate.
- Paystack test verify: unpaid or abandoned never reads as ok. A live key is
  gated on initialize and on verify. Gemini remains the only live-proven vendor.
- Vendor test events now cover Clerk, Gemini and DeepSeek gates as well, and the
  R2 event does a put then get round trip check when its env names are set.

## Exact remaining gate per item (47)

| Items | Area | Remaining gate |
|---|---|---|
| 15, 16, 27, 133, 189 | Clerk auth | Stored Clerk credential was wrong when called live. Peter reconnect, then social sign-in, admin MFA and expired session proof. Offline JWT and session shapes already tested. |
| 18, 113, 114, 115, 116, 117, 118, 147, 190 | Neon database | Stored Neon credential was wrong when called live. Peter reconnect with direct connection string, then migration, RLS isolation, quota concurrency and branch preview proof on a branch first. |
| 17, 80, 102, 103, 111, 192 | Paystack test money | No reconnect named. Test checkout and unpaid verify are proven in part. Remaining: paid test webhook or verify grant, replay, underpaid and reconciliation proof. Live key stays gated until name and policy gates open. |
| 22, 87, 88, 200, 201 | Gemini and DeepSeek chat | Gemini is live-proven. Remaining: entitled chat proof on the deployed surface and DeepSeek live fallback with stripped route log. DeepSeek prepaid balance is a payment step, not a reconnect. |
| 41, 65, 144, 172, 203 | Telegram parity | Bot delivery is live for the board. Remaining: public webhook URL, webhook secret through Secure Vault, link flow and parity proof. Deploy gate, not a reconnect. |
| 68, 74 | Board bundle in app | Signed bundle feed into the app with tier fencing. No vendor reconnect. Needs the bundle publish route proven end to end. |
| 85, 108, 110, 194 | Email and support routes | Resend account key, verified sender domain, SPF, DKIM and staged DMARC. Domain gate first, then one test email to the owner only. |
| 112 | Conversion audit | Conversion attempt record wired to live conversion calls. Vendor route gate, not a key reconnect. |
| 121, 191 | R2 storage and bundle contract | Backup route to R2 is already proven. Remaining: scoped bundle bucket token, signed put and get round trip on that bucket, bucket split. Offline SigV4 put and get now tested against a fake store. |
| 134, 196 | Security headers and Sentry | Sentry DSN through Secure Vault, one test error visible, redaction checked, source maps only to Sentry. Offline envelope and redaction now tested. |
| 161, 163 | Onboarding and PWA | Live auth, payment and chat surfaces plus push service and device proof. Deploy gate, not a reconnect. |
| 195 | Upstash limits | Free Redis REST URL and token through Secure Vault, then counter, expiry and route limit proof. Offline pipeline and fail-closed limit now tested. |
| 197 | Umami analytics | Free site website ID through Secure Vault, then one consent-gated event. Offline consent gate and send shape now tested. |
| 198 | Clarity insight | Consent-gated script with masking proof on the deployed site. Deploy gate. |
| 199 | Metabase dashboards | Metric views as code feeding dashboards on the real database. Neon reconnect first, then dashboard proof. |

## Proof commands

node --test app/public-app/test/vendor-proof.test.mjs app/public-app/test/vendors.test.mjs

## Money slice addendum, 17 Dec 2026 late WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. Offline
proof moves no count. Probing the adapters found real gaps, now fixed
and tested in app/tests/vendor47-money-offline.test.mjs (9 tests):

- Umami event data shipped personal data raw. Now scalar values only,
  secret-shaped keys dropped, strings stripped, consent still required.
- R2 keys had no scope. R2_KEY_PREFIX now fences put and get, zero
  network outside the prefix.
- Paystack, Bachs, Clerk session and Resend network failures threw,
  with error text that can carry key-shaped values. Now vendor-error
  shapes, no throw, no leak. Live Paystack keys stay gated.
- Neon malformed connection string threw. Now malformed_configuration,
  zero network, value never echoed.
- Upstash had a rate limiter but no quota charge. chargeQuota is one
  atomic pipeline, over-limit rolls back, a counter that cannot count
  denies.
- Resend had no receipt send. sendReceipt carries the VAT breakdown
  and an idempotency key from the receipt number.
- Clerk webhook upserted password-only users. Social login only now
  refuses them; social users still apply.
- Entitlement hard-expired. Tier now holds through a 7 day grace
  window, flagged, then downgrades to free.
- Referral grant was pure and could double-apply. The ledger credits
  once per pair, days only, paid referee only.

Exact reconnect blockers, unchanged: Clerk stored credential was wrong
when called live, Peter reconnect, then social sign-in, admin MFA and
expired session proof. Neon stored credential was wrong when called
live, Peter reconnect with the direct connection string, then
migration, RLS isolation, quota concurrency and branch preview proof
on a branch first. Every other vendor needs its key or domain through
Secure Vault, named in the table above. No buy, no spend, no deploy.
