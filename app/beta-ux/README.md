# GOAT beta public app and dashboard UX (slice 6)

> Reference only, 23 December 2026: this beta prototype is not a subscriber surface and receives no fixes. The canonical subscriber surface and dashboard are `app/public-app/` under C-02 and C-03 in `docs/canonical-decisions-2026-12-23.md`. Keep this prototype only as an accessibility reference for focus, labels, targets, and contrast. Proof here proves nothing for a paying subscriber. Nothing is deleted by this marker.

Local only. No hosting, no money, no publish. Open index.html in a browser.
Screens: home and pricing, first ten minutes with immediate trial pick,
dashboard, profile, subscription, settings, account, help, responsible
betting, billing trust, pending payment, legal shell drafts.
Rules live in ux-core.mjs. Tokens in tokens.css (44px targets, contrast pairs).
PWA: manifest.webmanifest plus service-worker.js caching shell and last report;
offline UI labels the last report stale.
Motion: ticker and reveal, transform and opacity only, pause control default
playing, offscreen pause, content never gated behind motion.
Accessibility: axe-core is not vendored and spend is $0, so critical and
serious classes are checked directly in tests and scripts/evidence.mjs
(labels, alt, lang, heading order, targets, focus, unticked consent).
Evidence: evidence/mobile.png, evidence/desktop.png, evidence/a11y-dom-checks.json.
Run: node --test test/beta-ux.test.mjs ; node scripts/evidence.mjs
Docs: docs/ holds Q11, Q13, Q18, Q21, Q113, Q114.
Gated next: rebrand and logo (owner), lawyer later for final legal text, live data
wiring (slice 2 logic), domain and publish (owner), axe-core in CI at deploy.
