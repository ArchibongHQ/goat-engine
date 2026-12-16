# Live-proof user dashboard contracts

Data-contract layer for the Section B user dashboard screens. Pure
functions: a validated board bundle plus an account snapshot go in,
screen models come out. No network, no vendor call, no invented user,
win, or code.

Screens covered: reports, slip codes, Feeling Lucky in app, history,
profile, meters, subscription, settings, thinking depth, responsible
controls, export and delete, account menu, help, pending payment, and
how billing works.

Rules enforced by tests:

- Tier fencing for Free Trial, JJC, Obong Owo, and Odogwu. A report
  outside the tier carries no body, no legs, and no code. Corners stays
  shadow on every tier while its flag is off.
- The Feeling Lucky code never rides in a screen model. It is revealed
  only by the explicit copy action, once daily, entitled tiers only.
  Callers must not log or report it.
- Pause and self-exclusion block board screens and cannot be shortened
  or reversed early, including by support. Limit raises wait 24 hours.
  Export and delete stay available throughout.
- Export carries every named section and no secret. Delete erases local
  data to an audit tombstone and queues vendor erasure (Neon, Clerk,
  backups) without claiming it done.
- Pending payment confirming is never an error state. Entitlement only
  on provider confirmation by signed webhook. No auto-renew.

Fixtures are synthetic and labelled. Slip code values in fixtures are
sentinels for leak tests, never real codes.

Run: `npm test` (targeted, concurrency 1).

Live proof still gated on: signed bundle feed into the dashboard, live
account snapshot from auth and entitlement services, hosted checkout
webhooks, and vendor deletion confirmations. This layer is ready to
consume each the day it lands; it does not fake any of them.
