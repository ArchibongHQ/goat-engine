# Lifecycle alerts, B53

Q32 reminders and the Q86 push gate now have a call site in the
public app. The reminder logic already lived in
`app/trial-lifecycle`; what was missing was a signed-in account
surface that uses it. That surface is
`app/public-app/lifecycle-alerts.mjs`, wired in `server.mjs`.

## Routes

- `GET /api/lifecycle-alerts`: own consent, pending reminders and
  mock outbox. Anonymous callers get 401.
- `POST /api/lifecycle-alerts/consent`: body is `channel`,
  `consent`, and optional `consentExpiresAt`. Unknown fields are
  refused, so a client cannot name another account or set its own
  expiry. Channels are email, WhatsApp, push and Telegram.
- `POST /api/lifecycle-alerts/unsubscribe`: cancels pending
  reminders and clears consent. A later explicit consent can
  schedule again.

## Rules

Expiry comes from server state only: the pass first, then the
Free Trial. With neither, the answer is `no-expiry-known` and
nothing is scheduled. No consent means no schedule. Expired
consent is refused by the Q32 module. Reminders land at expiry
minus 24 hours, at expiry, and at win-back day 7. Scheduling is
idempotent per account, channel and expiry.

## Honest gate

Delivery is `mock-outbox-only`. Due reminders land in the own
in-memory outbox once, on read. No email, WhatsApp, Telegram or
push message leaves the process. Every payload says live sending
is gated on deploy. For push, the payload carries the Q86 config
state: not configured until an HTTPS origin and VAPID keys land
through Secure Vault. Count of live sends from this slice: 0.

State is in memory per account and is lost on restart. That limit
is named in the module. The upgrade path is the Neon persistence
slice at deploy.

## Proof

`app/public-app/test/lifecycle-alerts-b53.test.mjs`, 5 tests
against the real server: no consent and smuggled fields refused,
consented push schedule with the gate named, due reminders in the
own mock outbox once with a second account seeing nothing and
unable to unsubscribe the first, unsubscribe plus re-consent, and
no expiry known with nothing invented.

Live proof still owed, gated on Peter: public deploy, a real
channel account, and VAPID keys for push. Until then Q32 and Q86
stay BUILT, not DONE.
