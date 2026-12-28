# Defter website (web-home)

`index.html` is the published Defter website as one self-contained file.
Open it in any browser; it needs no server and no build step.

## How changes flow

Standard dev practice, owner instruction 16 Dec 2026:

1. Make the change locally first (this folder, or the site builder).
2. Confirm it locally: render check, `node app/web-home/test/design.test.mjs`,
   `node app/web-home/test/upgrade.test.mjs`,
   `python3 -m unittest discover -s app/web-home/test -p 'test_*.py'`,
   banned dash count zero.
3. Only then push: feature branch, atomic Conventional Commit, pull request,
   CI green, merge to `main`. Never commit directly to `main`.
4. The repo copy and the published site must match. If they differ, the
   repo is stale and that is a defect to fix, not a state to accept.

## Notes

- Brand Guide link lives in the footer only, exactly once. The test guards it.
- Final launch copy, recorded 23 Dec 2026: Defter brand, black, sky blue and white. No beta labels, no testimonials and no example
  testimonial cards: real testimonials fill only from a permission log,
  and none is published today. Payment provider and rail mentions stay
  off the homepage; prices and the legal refund disclosure stay.
- Conversion truth: SportyBet is the source. Bet9ja, 1xBet, BetKing,
  MSport, Betano and Premier Bet are built in local shape only. Betway
  conversion is refused and no Betway link is offered. 0 live routes are
  proven. A route changes state only on proof.
- Referral: give 3 days, get 3 days only when an invited friend starts a
  first paid pass within the 30 day pending claim window, up to 10 friends
  per account, access time only and never cash. Support is the in-app support thread, reference shape
  SUP-YYYYMMDD-0000.
- Legal pages carry one dated record (23 Dec 2026, version 2026-12-23)
  with blocked legal facts named plainly. No entity, address or email is
  invented. Live paid use stays blocked until those facts are verified
  and published.
- Canonical base https://usedefter.app, `robots.txt` and `sitemap.xml`
  use the planned domain. That is blocked until the domain is bought and
  pointed here. Private surfaces follow `PRIVATE-NOINDEX.md`.
- `test/public-truth.test.mjs` is the copy scan: old brand, beta labels,
  unproven conversion claims, placeholder legal text, missing canonical
  or social cards all fail it.
- Hits ticker data is generated from the previous day scorecard record with
  `python3 app/web-home/tools/generate_ticker.py`. The generator refuses a
  missing, unreadable or wrong-date record and any count mismatch. The lead
  chip always carries count, date and hit rate together. Refresh the dated
  hits before every publish; never relabel old hits as yesterday.
- Primary call to action is Try Free Trial. Payment, signup and login links
  use hash hrefs until their real destinations exist, and clicking one must
  not jump the page.
- Hero phone and hits ticker animate in full on desktop and mobile, even
  with Reduce Motion on, by owner decision. Manual pause toggles default to
  playing. Do not claim reduced-motion compliance.
- Motion is rich by owner order: marquees, reveals, counters, ways
  auto-cycle, stack sequence, challenge particles and ambient orbs all
  run, with a site pause toggle, offscreen pause and hidden-tab pause.
  Content stays visible with script off. The hits ticker is frozen:
  do not touch its markup, CSS, JS or data in motion work.
- Aggregate measurement events live in `MEASUREMENT.md` and `analytics-events.json`. Session recording is off. No
  analytics script ships without real IDs and approved privacy wording.
- GitHub holds code only. It is never the deployment target.
