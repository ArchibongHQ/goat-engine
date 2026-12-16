# GOAT AI website (web-home)

`index.html` is the published GOAT AI website as one self-contained file.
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
- Final-state investor copy carries no added beta, preview, placeholder or
  design-example labels. The eight example testimonial cards beside the
  scored record are headed Example testimonials for investors, carry the
  disclosure that they are illustrative examples only and not real
  subscriber quotes, and each card is badged Example testimonial, per the
  owner approval of 16 Dec 2026 aligning this repo copy with the published
  site. Real testimonials fill only from a permission log.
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
- Measurement events and A/B hypotheses live in `MEASUREMENT.md`. No
  analytics script ships without real IDs and approved privacy wording.
- GitHub holds code only. It is never the deployment target.
