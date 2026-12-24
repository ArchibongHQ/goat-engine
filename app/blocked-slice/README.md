# Blocked slice proof helpers

Built 17 Dec 2026 to move gated items as far as they can go with no spend
and no owner login, payment or one-time code. Localhost and test mode only.

What is here:

- Live scores by AI search, day-one route. Sourced results only, snippet
  kept word for word, label on every answer: AI search result, not a
  licensed live feed. No source means unavailable. Nothing is invented.
- Flutterwave second naira rail in the shape the payments module expects.
  Test keys only. A live key fails closed. Webhook hash checked in
  constant time, and a payment still needs server verification before any
  entitlement. Prospa stays a settlement bank account in this slice until
  its API terms are confirmed in writing.
- Receipt builder: sequential number, VAT at 7.5 percent shown as a
  breakdown, test receipts labelled as test. VAT treatment, the tax ID
  line and e-invoicing wait for accountant and counsel sign-off.
- Referral grant: give 3 days, get 3 days, access time only and never cash,
  only after the invited friend starts a first paid pass. A claim alone is
  pending for 30 days and grants nothing.
- Founding badge and price lock for the first cohort of 50, locked while
  the member stays subscribed.
- Intercom preparation: cost checked 17 Dec 2026, no free plan, 14-day
  trial with no card, Essential 19 USD per seat per month billed annually
  for new customers, list 29 USD, monthly 39 USD, Fin 0.99 USD per
  outcome. Nothing loads until spend is approved and the user consents.

What this does not prove: live vendor calls, live money, public deploy,
real beta users, or counsel approval. Those gates stay open and named.
