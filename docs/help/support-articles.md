# Support help articles, macros, and report a problem (Q31)

Owner: Peter Archibong (ArchibongHQ)
Status: ready to publish. Publishing on the live site and staffing
the response windows are the remaining Q31 steps. Drafts below expand
the ten local-draft articles in `app/admin-ui/server.mjs`
(`SUPPORT_ARTICLES`, `SUPPORT_MACROS`). Support drafts are reviewed
by a human before sending; nothing auto-sends.

Response windows: top tier instantly, next tier within 4 hours,
entry tier within 24 hours, free trial help articles first. An
acknowledgement confirms receipt only. It is not a resolution
promise. Support will never ask for a password, a one-time code, or
card details.

## 1. How billing works
You pay for a pass. There is no auto-renew. When the pass ends,
access ends until you pay again. Prices and renewal terms show
before you pay, and the cancel path is short.

## 2. Paid but no access yet
Access starts when the payment provider confirms your payment. If it
takes over 2 minutes, report a problem with your payment reference.
Never send card details.

## 3. Convert a code between bookmakers
Paste the code, pick the bookmaker it came from and the one you
want. Bookmaker choice is compulsory. A leg that cannot be matched
at the target bookmaker is left out and named, never swapped in
silently.

## 4. Why a board was withheld
A withheld board means a safety check failed. We would rather send
nothing than send a board we cannot stand behind. Your pass day is
credited for a missed board.

## 5. Reading a pick rationale
Every pick shows the market, the odds, the confidence, and the
reasons from the match data. Confidence is judgement until enough
scored days allow fitted calibration. Nothing is a guarantee.

## 6. Challenge rules
Five categories a day. Winners are verified before any prize is
fulfilled.

## 7. Code Hub rules
Shared codes must name the bookmaker. Posts that break the rules are
removed with a reason recorded.

## 8. Pause, limits, and self-exclusion
You can pause or self-exclude at any time. Lower-variance slips come
first, and Lottery slips sit behind an explicit tap. A
self-exclusion cannot be reversed early, by anyone, including
support.

## 9. Refunds and duplicate charges
Send the payment reference. A duplicate charge is refunded to the
payment method used. Refund terms follow the billing policy page.

## 10. Account and sign-in help
Use the sign-in route for your account. Support will never ask for
your password or a one-time code. You can export or delete your
conversation in settings.

## Macros (human reviewed before sending)
- payment-confirming: payment still confirming, access starts on
  confirmation, reference noted.
- payment-reference-ask: send the payment reference, never card
  details.
- conversion-failed-leg: unmatched leg left out and named, rest of
  the code ready to load.
- board-withheld: safety check failed, no code issued, pass day
  credited.
- account-signin: use the sign-in link, never share a password or
  one-time code.
- harm-self-exclude: exclusion recorded, cannot reverse early, help
  links on the responsible betting page.

## Report a problem
Fields: tag (payment, conversion, board, account), summary, and an
optional payment reference for payment tags. The form must be
reachable by signed-in users, not operators only. Every report gets
an instant acknowledgement with a reference ID, enters the tier
queue, and is triaged by tag with the response windows above.

## Tags, satisfaction and the report flow (Q31, 17 Dec 2026)

Every article and macro carries one tag: payment, conversion, board or
account. The source of truth is `app/support/src/articles.mjs`
(`SUPPORT_ARTICLES`, `SUPPORT_MACROS`, `SATISFACTION_QUESTION`,
`REPORT_PROBLEM`). The public app and admin both read that module, so
the words a user reads and the words support sends cannot drift apart.

After a ticket is resolved, ask once: "Did this solve your problem?"
Answers: yes, partly, no. No free text is required. The answer is
stored with the ticket tag, so weak spots show up by tag.

Report a problem, step by step: pick a tag, write a short summary, add
the payment reference for payment tags, send. The reply is instant and
carries a reference ID. It confirms receipt only. The ticket enters
the tier queue: top tier instantly, next tier within 4 hours, entry
tier within 24 hours, free trial help articles first. Staffing those
windows is the beta step that remains. Real inboxes wait on the domain.
