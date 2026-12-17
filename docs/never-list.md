# Never list (Q17)

Owner: Peter Archibong (ArchibongHQ)
Status: ready to land, unsigned. Signing this wording is the owner step
that closes Q17. Until signed, treat this page as a draft.

Revenue comes from subscriptions and passes only. The following are
never part of the business model, in the product, in marketing, or in
any merchant or partner description:

1. Bookmaker affiliate or referral income, in any form, including
   commission, revenue share, cost per acquisition, or paid placement.
2. Bet placement on behalf of a user.
3. Holding user funds, stakes, or bookmaker balances.
4. Odds comparison as the primary feature.
5. A tipster marketplace, or selling another person's picks.
6. Custody of bookmaker credentials. Users load their own codes with
   their own accounts.
7. Guaranteed-win, profit, or risk-free claims. Public numbers follow
   the claims policy in `docs/claims-policy.md`.
8. Selling personal data.
9. Auto-renewing a pass without the user choosing to pay again.
10. Padded slips, invented users, or unlabelled example testimonials.

Enforcement in code: `checkRevenueSource` in
`app/qqueue/direction/src/index.mjs` rejects affiliate, referral, and
bookmaker income, and sends any unknown source to owner approval
against this list. A new revenue source is allowed only when it is a
subscription or pass, or when the owner records a signed exception
that amends this page first.

Merchant description sentence, for payment provider review: "A
subscription service that analyses football fixtures and converts
slip codes between bookmakers. It does not place bets, hold user
funds, or earn bookmaker affiliate income."
