# Incident pack (Q62 local skeleton)

Placeholder runbook. Names, phone numbers and paging routes are filled in at
deploy time through the secure vault flow, never in this file.

## Severity levels

- SEV-1: payments down, daily bundle stale over 2 hours, data breach suspected,
  entitlement granting without payment. Page owner immediately, status page
  update within 30 minutes.
- SEV-2: one bookmaker conversion direction down, chat fallback exhausted,
  Telegram bot down while web works. Notify owner same hour, status page note.
- SEV-3: cosmetic defect, single help article wrong. Daily digest.

## First 30 minutes (any SEV-1 or SEV-2)

1. Write down time (WAT), who noticed, reference IDs, what users see.
2. Flip the matching kill switch if money or entitlement is at risk (reason required).
3. Post status page note: what is affected, what still works, next update time.
4. Preserve evidence: logs, webhook payloads, audit entries. Do not edit records.
5. If breach is suspected, start the breach clock and call counsel. The audit
   queue flags a possible 72-hour NDPC notification duty; counsel confirms
   trigger and format before any filing.

## Templates

- Board late: "Today's board is delayed. Your pass will be extended by one day
  automatically if the board does not publish. Next update at [time] WAT."
- Payments confirming slowly: "Your payment is safe. Confirmation is taking
  longer than usual. Reference [id]. We will message you when your pass starts."
- Conversion direction down: "Conversion to [bookmaker] is paused. Your quota
  for failed attempts in this window will be returned. Other directions work."

## Drills before beta

- [ ] Tabletop: leaked signing key (revoke, republish, notify).
- [ ] Tabletop: forged payment webhook (reject, alert, no entitlement).
- [ ] Restore drill from encrypted backup, dated, inside 30 days of beta exit.
- [ ] Late board drill including automatic +1 day credit (Q15).
