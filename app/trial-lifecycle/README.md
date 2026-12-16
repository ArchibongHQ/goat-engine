# Trial lifecycle: Q19 preview and Q32 reminders

Local only. No network, no live bookmaker call, no real message send, no spend.

## Q19 Free Trial conversion preview

One free preview per trial. The user opts in twice: `requestOptIn` issues a
token, `confirmOptIn` must return that token before any preview runs. The
preview shows per-leg results in the conversion shape (`ok`, `targetMarket`,
`flags`) through an injected `previewLeg` interface. It never mints a booking
code (`code` is always null, and a code returned by the interface is dropped)
and never charges conversion quota (`quotaCharged` is 0; the quota ledger is
read only to prove the balance did not move). An expired trial, a paid tier,
or a missing opt-in is refused without burning the one preview. The same
idempotency key replays the one preview; a second key is refused as
`preview-already-used`.

## Q32 lifecycle reminders

Consented reminders only, on the channel the user chose (`telegram`, `email`,
`whatsapp` or `push`): 24 hours before expiry, at expiry, and a win-back 7 days after
expiry. Scheduling is idempotent, changing channel cancels pending reminders
on the old channel, and `unsubscribe` cancels pending reminders and blocks
re-scheduling. `dispatchDue` is a mock send into an injected outbox array and
sends each reminder once. Payloads carry only the opaque user id, kind,
channel, template and scheduled time. Email, phone and name inputs are
dropped at schedule time and never reach a payload. Consent may carry an
expiry (`consentExpiresAt`, or `consent: { granted: true, expiresAt }`);
expired consent is refused as `consent-expired` on every channel and
schedules nothing.

## Q32 one-tap re-checkout intent

`createOneTapRecheckout({ secret }).intent(...)` creates a signed confirm
card and charges nothing. The card follows the confirm card shape (`id`,
`tool`, `userId`, `argsHash`, `preview`, `issuedAt`, `expiresAt`, `cardHash`,
HMAC signed, 5 minute life) with preview `{ tier, amountKobo, currency }`.
The amount is caller supplied in kobo; no price is invented here. A charge
function passed in is never called by intent: charging stays behind the user
confirming the card in the payments slice. The same idempotency key replays
the same card. Expired consent is refused as `consent-expired` with no card,
and no secret means no card (`secret-unconfigured`), never an unsigned one.
`verifyRecheckoutCard` refuses tampered, wrong-user and expired cards.

## Not built, named

Q19 A/B beta variants are not built in this slice. No variant assignment,
exposure logging or experiment readout exists here; the preview above is the
single variant. That gap stays open for the beta matrix until a slice builds
it.

## Shapes reused by interface

Entitlement `{ userId, tier, activatedAt, expiresAt }` follows the payments
shape. Legs follow the conversion shape. Nothing is imported from the
payments or conversion slices, so this module stays decoupled until wiring.

## Tests

`node --test test/*.test.mjs` (also `npm test` in this directory).
