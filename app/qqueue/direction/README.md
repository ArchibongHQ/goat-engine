# Direction Q03 to Q21, local beta slice

Local code, tests and docs for the Direction part of the Claude and DeepSeek
queue. Nothing here moves money, calls a vendor, holds a secret, or needs
hosting. Steps that need Peter, counsel, the new name, or money are labelled
PLACEHOLDER and listed as gated in docs/GATED.md.

## Run

```bash
node --test test/*.test.mjs
```

Node standard library only. No install step.

## What is built

- Q03 SpendEnvelope: monthly cap, separate beta cap, per-vendor caps and
  80 percent alerts. Virtual cards are placeholders. No card number is stored.
- Q04 and Q05: paying users route to a paid no-training tier, free tier is
  testing only, and the fallback only ever receives redacted text.
- Q06 Template-first routing: codes, balance, expiry, help and pricing answer
  from templates with a route log. Free text goes to a small model placeholder,
  explanations to a large model placeholder.
- Q07 Backup health check: alert past 25 hours, last verified restore shown.
- Q08 Account lockdown checklist for seven owner accounts, placeholder gated.
- Q09 Claims and proof gate: banned words, minimum sample of 30, required
  hit rate, stated confidence, CLV, coverage, flat-stake ROI, date and
  reproducibility. Testimonials need permission. Design examples need a label.
- Q10 Tamper-evident ledger: SHA-256 hash chain. Publish the bundle
  fingerprint before kickoff, publish the score against it after results.
  Any altered entry breaks verification.
- Q11 Beta cut list as data, with a lookup helper.
- Q12 Beta exit scorecard evaluator with the queue thresholds.
- Q13 North-star: weekly engaged paying subscribers, plus median minutes
  from verified payment to first code copied.
- Q14 Harm by design: lower-variance slips first, Lottery and 1000 plus odds
  behind an explicit acknowledgement, self-exclusion that support cannot
  reverse early, session and spend information reminders.
- Q15 Missed-board credit: automatic plus one day for active passes,
  idempotent per board date, with the user message text.
- Q16 Continuity plan placeholder, including the owner unreachable 72 hours
  note. Deputy and break-glass folder are Peter steps.
- Q17 Never list and a revenue source check that rejects affiliate and
  bookmaker income.
- Q18 Basketball as a later phase with a written trigger: football CLV
  positive over 30 scored days, then a scoping brief.
- Q19 Free Trial conversion preview: one attempt, per-leg report, no code
  minted. Lead capture is double opt-in placeholder, no separate waitlist.
- Q20 Pricing research placeholder: four questions on day 5, founding prices
  locked, consented interviews. FX guard reviews prices on a 10 percent
  naira move and tracks cost per paid user in dollars and naira.
- Q21 Moat register, a positioning check that blocks competitor allegations,
  and a cut-candidate test for features that strengthen no moat.

## Honest limits

This slice proves local logic only. It does not prove a live board, live
payments, a live backup restore, enrolled hardware keys, or verified AI
vendor terms. Those stay gated in docs/GATED.md until proven on the live
surface.
