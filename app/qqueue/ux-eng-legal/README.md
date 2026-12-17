# Q-queue slice 5: UX, engineering, legal, growth (Q84 to Q118)
Local beta ready placeholders. No secrets, no money, no hosting. Public app is not edited here.
Admin screens live in ../admin-ui and are served by the one-command local runner.

Run: node scripts/run-local.mjs  (admin UI at the printed local address)
Test: node --test test/*.test.mjs ../admin-ui/test/*.test.mjs

## Q map
Q84 first ten minutes: src/onboarding.mjs, docs/first-ten-minutes.md
Q85 pending payment: src/pending-payment.mjs
Q86 PWA offline: src/pwa.mjs, manifest.webmanifest, service-worker.js, docs/pwa-offline.md
Q87 chat UX: src/chat-ux.mjs, docs/chat-ux.md
Q88 tokens: src/tokens.mjs, tokens.css, tokens.dtcg.json
Q89 WCAG gate: src/wcag-gate.mjs, docs/accessibility.md
Q90 i18n: src/i18n.mjs
Q91 brand placeholder: src/brand.mjs, docs/brand-kit.md
Q92 state catalogue: src/states.mjs
Q93 consent: src/consent.mjs
Q94 flags: src/flags.mjs plus admin flags screen
Q95 privacy sharing: src/sharing.mjs
Q96 Telegram parity: src/telegram-parity.mjs
Q97 one implementation: src/boundary.mjs
Q98 odds alerts roadmap: src/odds-alerts.mjs
Q99 ADRs: repo docs/adr/ (records 0003 to 0007 came from here)
Q100 definition of done: docs/definition-of-done.md
Q101 trunk flow, Q102 task tracking: docs/trunk-flow.md
Q103 money-path tests: src/engineering.mjs, test/engineering.test.mjs
Q104 baseline CI: ci-baseline.json, scripts/check-baseline.mjs
Q105 one-command local: scripts/run-local.mjs
Q106 DORA-lite: src/engineering.mjs, admin overview
Q107 IP hygiene: docs/ip-hygiene.md
Q108 release and device matrix: docs/release-device-matrix.md
Q109 OpenAPI: openapi.json
Q110 counsel, Q111 privacy, Q112 terms, Q113 SEO, Q114 acquisition, Q115 handles,
Q116 insurance, Q117 education, Q118 re-sequencing: docs/ each, gated items named inside.
Admin UI: ../admin-ui (overview, users, payments, board runs, moderation, support, costs,
kill switches, audit, vendors, flags).
