# Board product wiring (local)

Local read models and wiring for the daily board product. No engine
delivery files are touched, no live bookmaker or Telegram calls are made,
and no winners or proof are invented. Fixture codes are synthetic,
labelled as such, and never bookable.

What is built here:

- This envelope is the canonical Q43 bundle contract. Its publish
  path is src/publish-gate.js with the thin src/publish-cli.js
  entry. The bundle-bridge contract and the daily ledger are
  separate shapes, named in their own docs, not this gate.

- Signed bundle consumer (Q43, Q10): Ed25519 verify, SHA-256 fingerprint,
  sequence and anti-replay, bundle expiry, key validity windows with
  overlap for rotation. Missing rationale or an empty booked code rejects.
- Board read model from the codes.json shape: the approved 13 user
  categories (Steady 2, Steady 5, Bold 10, Bold 20, Long 50, Long 100+,
  Goal Rush, Corners 10, Halves 10, Value Picks, Banker Treble,
  Clean Sheet, and the labelled Lottery ticket). Empty categories stay
  empty and are never padded, Corners 10 included. Slips match by
  internal category id first, so a renamed thin slip keeps its row and
  shows its display name; old input with no id falls back to the
  display name. Shadow categories (xG 10, NONSENIOR) are stripped
  before signing and reported without a code, never counted. Retired
  names never reach a tier or chat. Overnight is an early Odogwu row
  only. The specialist six are Goal Rush, Corners 10, Halves 10,
  Value Picks, Banker Treble and Clean Sheet.
  Fixture: fixtures/board-2026-12-16.json, a synthetic board
  (Lottery ticket TEST40 40 legs, clean categories empty, shadow
  NONSENIOR TEST01 in the input so stripping is proven). The codes are
  invented test values, labelled synthetic in the fixture. Real
  booking codes must never be committed to the repo, a fixture, a
  test, or a pull request body.
- Per-tier read models (Q69): Free Trial one pick and no codes (D22),
  JJC board and slips, Obong Owo adds Feeling Lucky (D17) and specialist
  (D15), Odogwu adds the early report and early Overnight row (D16).
  Bookmaker wall (D24) lists conversion targets as mock only.
  Daily report (D13) and scored performance (D26) read from the board
  and signed ledger aggregates only.
- Honest surfaces: xG coverage, calibration display, Corners 10
  specialist label with APWin shadow, goals-rich harm, NB/Dixon shadow rows, hypothesis
  registry, signed ledger and scored share, board review loop,
  Karpathy Loop surface. Absent data is labelled, never filled in.
- Challenge (five categories, one entry each, 30 minute lock, empty
  leaderboard stays empty), Code Hub (compulsory bookmaker, today only,
  report), Rewards (earn, redeem catalogue, expiry) views over the
  existing backend stores.
- Conversion (D5, D18): per-leg partial failure stays visible, audit
  record per attempt (Q34), sandbox kill switch defaults to mock only
  with no credential custody (Q63). Live conversion calls are gated.
- Telegram parity contract (Q67, Q96): secret token webhook, update
  dedupe, independent kill switch, same tier read model as the app,
  blocked bot marks unreachable with email fallback. WhatsApp
  auto-reply is shape only and gated.

Gated, not built here: Challenge prize budget and final rules (owner:
Peter, with counsel), corners promotion on scored days (owner: engine
scoring), live conversion calls behind the kill switch (owner: counsel
and ToS clearance), live Telegram webhook deployment and WhatsApp send
(owner: deploy slice).

Tests: app/tests/board-product.test.js and
app/tests/board-product-reviewer.test.js (tampered bundle, stale board
label, tier leak). They run under the app CI npm test step. A scanner
(app/scripts/scan-fixture-codes.mjs, CI step plus
app/tests/fixture-code-scan.test.js) rejects real-looking booking
codes in fixtures, tests and READMEs, allows synthetic TEST40 and
TEST01, and reports file and line only, never the code value.
