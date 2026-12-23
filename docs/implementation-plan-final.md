# GOAT final implementation plan

> Superseded note, 23 December 2026: where this plan names Intercom as the launch support desk, Telegram first operator alerts, or a settled single host, `docs/canonical-decisions-2026-12-23.md` governs instead. Support is in app threads with the God Mode queue under C-05, operator alerts are Slack only under C-11, cancellation and credit claims run in the canonical thread under C-20, and hosting provider, size, and exact total are blocked under C-10. The rest of this plan stays readable as history and context. Conflicting lines carry no instruction value.

Date: 17 December 2026, WAT. Owner: Peter Archibong (ArchibongHQ).
Companion: docs/goat-prd-final.md. This plan folds in all 48 competitor parity milestones: Must match 18, Must beat 12, Technical 10, Skip 8. IDs CP-01 to CP-48 and acceptance tests AT-CP-01 to AT-CP-48 match the PRD exactly.

## Sequence

Phase 0 launch, P0: CP-01 to CP-20, CP-31, CP-32, CP-33, CP-34, CP-39. Longest pole is bookmaker coverage CP-15: terms check first per bookmaker, then adapter CP-31, identity proof CP-32 and pair fixtures CP-33 before any route is claimed. Public scored record CP-07 and calibration CP-20 ship with the board, not after it. CP-19 board coverage audit built locally 18 Dec 2026 in app/public-app/board-feed.mjs, and the daily merge writes the fixture universe into verdicts.json from files/merge_main.py (docs/BOARD-COVERAGE-CP19-2026-12-18.md); live proof owed.

Phase 1 first release after launch, P1: CP-21 to CP-29, CP-35, CP-36, CP-37, CP-38, CP-40. Order inside the phase: best price and convert to all (CP-21, CP-22) on the Phase 0 adapter contract, then fan out, X and WhatsApp surfaces (CP-23, CP-24, CP-29), then public API, queue, cache, observability and webhooks (CP-35 to CP-38, CP-40) once internal routes are stable.

Phase 2 expansion, P2: CP-30 API, SDKs and MCP for developers and agents, after CP-35 public API design is proven in Phase 1.

Skip guardrails, never: CP-41 to CP-48. Each release checklist confirms absence. Copy scans block dollar pricing for Nigerian users, unsourced ratings, safe bet naming, multi sport claims before football parity, affiliate only revenue, watermark led upgrades, copied rival names or copy, and unproven bookmaker counts.

## Technical milestones, 10

| ID | Priority | Requirement | Acceptance test | Status at fold-in |
|---|---|---|---|---|
| CP-31 | P0 | Adapter architecture per bookmaker | AT-CP-31: each bookmaker sits behind one adapter with load code, read slip, search events, book code and status methods, plus a capability flag table. Adding a bookmaker touches no core code. | conversion adapters exist in part, formal contract missing. |
| CP-32 | P0 | Identity matching with exact market, specifier and outcome | AT-CP-32: ambiguous match drops with reason, never guesses, every drop logged with source and target names. | has the rule, needs test proof per pair. |
| CP-33 | P0 | Test fixtures per bookmaker pair | AT-CP-33: saved real codes per pair replay in CI, converted counts and skipped reasons asserted, suite runs before merge. | saved synthetic pair fixture pack built locally 18 Dec 2026 in app/conversion/fixtures/pair-fixtures.json with strict validator and exact replay in app/conversion/src/pair-fixtures.js, run by the conversion suite in the local gate. Saved real codes and live route proof owed, gated on counsel and bookmaker terms. See docs/PAIR-FIXTURES-CP33-2026-12-18.md. |
| CP-34 | P0 | Credit metering with reserve and refund | AT-CP-34: failed target costs nothing, balance and charge shown on every result, charge order documented. | built locally 18 Dec 2026 in app/conversion/src/credits.js, wired into the conversion service: reserve per target in listed order, all or nothing, failed target refunded, balance and charge on every receipt, tests pass. Live proof owed. See docs/CREDIT-METERING-CP34-2026-12-18.md. |
| CP-35 | P1 | Public API design | AT-CP-35: versioned REST, key auth on backend only, idempotency keys, error envelope with request id, OpenAPI, capabilities and bookmakers catalogs, rate limit headers. | built locally 18 Dec 2026 in app/public-app/public-api.mjs, wired under /api/v1: keys minted by a signed-in user, shown once, stored hashed, key in a URL refused, idempotency replay with reuse refused, one error envelope with request id, capabilities and bookmakers catalogs, OpenAPI 3.1, rate limit headers on reads and writes, tests pass. Durable key storage and live proof owed. See docs/PUBLIC-API-CP35-2026-12-18.md. |
| CP-36 | P1 | Queueing for bulk work | AT-CP-36: convert to all and bulk jobs return a job id, progress polls, partial results stream, per target time budget enforced. | built locally 17 Dec 2026 in app/conversion/src/spike.js: bounded FIFO queue (2 running, 20 waiting, 5 active per user), queue-full refusal before any quota charge with the key left retryable, charge at attempt start so queued cancel is free, queue position and direction poll cursor, per-target budget, 30-minute result expiry and 200-job retention cap, tests pass. In-memory only: durable queue and live proof owed. |
| CP-37 | P1 | Caching with short life | AT-CP-37: same code converted twice inside 30 minutes books once, cache key includes code, source, target and market set, odds age shown. | built locally 17 Dec 2026 in app/conversion/src/ops.js, wired into the service, tests pass. Live proof owed. |
| CP-38 | P1 | Observability | AT-CP-38: every conversion logs request id, pair, counts, skipped reasons, latency and failure class, dashboard shows success rate per pair, alert fires when a bookmaker route breaks. | built locally 17 Dec 2026: per-attempt telemetry, pair summary with success rate, route-break alert after 3 straight failures, tests pass. Dashboard surface built locally 17 Dec 2026 in app/conversion/src/pair-dashboard.js: broken, degraded, healthy and idle routes worst first, rate recomputed from counts, whitelisted fields only, escaped HTML, tests pass. Admin route serving it built locally 17 Dec 2026: GET /admin/conversion/pairs, operator role, JSON and escaped HTML, 503 fail-closed when telemetry unwired. Live alert route owed. |
| CP-39 | P0 | Security and abuse control | AT-CP-39: rate limits per IP, account and key, bot challenge on signup, keys hashed at rest, webhook signatures verified, no bookmaker passwords ever asked or stored. | partial: local rate limits per address, account and key built 17 Dec 2026 in app/public-app/rate-limit.mjs, wired into the server gate, tests pass (docs/RATE-LIMITS-CP39-2026-12-17.md). Edge or Upstash counter, bot challenge and live proof owed. |
| CP-40 | P1 | Webhooks and signed events | AT-CP-40: track and settlement events delivered with signature, retry with backoff, replay protection. | built locally 17 Dec 2026 in app/conversion/src/webhooks.js: signed track and settlement events, retry with capped backoff and Retry-After, receiver check refuses tamper, stale clock and replay, tests pass. Guarded transport added locally 17 Dec 2026 in app/conversion/src/webhook-transport.js: SSRF checks on the URL text and every DNS answer, redirects never followed, one lookup-plus-send deadline, header allowlist, reply stripped to status and Retry-After. DNS pinning into the socket, live transport wiring and live delivery proof owed. |

## Full mapping, 48

| ID | Group | Priority | Phase | PRD home | Acceptance |
|---|---|---|---|---|---|
| CP-01 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-01 |
| CP-02 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-02 |
| CP-03 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-03 |
| CP-04 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-04 |
| CP-05 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-05 |
| CP-06 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-06 |
| CP-07 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-07 |
| CP-08 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-08 |
| CP-09 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-09 |
| CP-10 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-10 |
| CP-11 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-11 |
| CP-12 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-12 |
| CP-13 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-13 |
| CP-14 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-14 |
| CP-15 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-15 |
| CP-16 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-16 |
| CP-17 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-17 |
| CP-18 | Must match | P0 | Phase 0 launch | PRD Must match | AT-CP-18 |
| CP-19 | Must beat | P0 | Phase 0 launch | PRD Must beat | AT-CP-19 |
| CP-20 | Must beat | P0 | Phase 0 launch | PRD Must beat | AT-CP-20 |
| CP-21 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-21 |
| CP-22 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-22 |
| CP-23 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-23 |
| CP-24 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-24 |
| CP-25 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-25 |
| CP-26 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-26 |
| CP-27 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-27 |
| CP-28 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-28 |
| CP-29 | Must beat | P1 | Phase 1 first release after launch | PRD Must beat | AT-CP-29 |
| CP-30 | Must beat | P2 | Phase 2 expansion | PRD Must beat | AT-CP-30 |
| CP-31 | Technical | P0 | Phase 0 launch | Plan Technical, PRD Technical requirements | AT-CP-31 |
| CP-32 | Technical | P0 | Phase 0 launch | Plan Technical, PRD Technical requirements | AT-CP-32 |
| CP-33 | Technical | P0 | Phase 0 launch | Plan Technical, PRD Technical requirements | AT-CP-33 |
| CP-34 | Technical | P0 | Phase 0 launch | Plan Technical, PRD Technical requirements | AT-CP-34 |
| CP-35 | Technical | P1 | Phase 1 first release after launch | Plan Technical, PRD Technical requirements | AT-CP-35 |
| CP-36 | Technical | P1 | Phase 1 first release after launch | Plan Technical, PRD Technical requirements | AT-CP-36 |
| CP-37 | Technical | P1 | Phase 1 first release after launch | Plan Technical, PRD Technical requirements | AT-CP-37 |
| CP-38 | Technical | P1 | Phase 1 first release after launch | Plan Technical, PRD Technical requirements | AT-CP-38 |
| CP-39 | Technical | P0 | Phase 0 launch | Plan Technical, PRD Technical requirements | AT-CP-39 |
| CP-40 | Technical | P1 | Phase 1 first release after launch | Plan Technical, PRD Technical requirements | AT-CP-40 |
| CP-41 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-41 |
| CP-42 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-42 |
| CP-43 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-43 |
| CP-44 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-44 |
| CP-45 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-45 |
| CP-46 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-46 |
| CP-47 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-47 |
| CP-48 | Skip | Skip | Never, guardrail | PRD Skip | AT-CP-48 |

## Betting-gap features, 6, approved 18 Dec 2026

Recorded 18 Dec 2026 beside the 48 parity milestones. The parity count and mapping above do not change. All six are planned feature releases, seeded in the admin milestone releases in the editable milestone shape (id, title, phase, status, notes, owner) and listed in the README planned feature releases. No feature build is part of this record. The beta checklist count is not changed here. Whether the checklist total should grow by six is a separate decision, still open.

Sequence: BG-01, BG-02 and BG-03 at launch, with the board and booking flow they guard. BG-04 in beta phase 2, after beta phase 1 has produced real subscriber bet history on the CP-12 ledger. BG-05 and BG-06 later, after beta, tuned on real bonus terms and real user behaviour instead of guesses.

| ID | Seed id | Phase | Depends on | Acceptance |
|---|---|---|---|---|
| BG-01 | bankroll-guardrail | launch | subscriber account, CP-12 ledger stake record | AT-BG-01 |
| BG-02 | slip-trimmer-warning | launch | slip win chance from pick confidence, booking flow | AT-BG-02 |
| BG-03 | best-price-before-booking | launch | CP-21 best price routing, proven routes only | AT-BG-03 |
| BG-04 | personal-records | beta phase 2 | CP-12 ledger plus beta phase 1 bet history | AT-BG-04 |
| BG-05 | bonus-real-value | later, after beta | real bonus terms per bookie, checked at build time | AT-BG-05 |
| BG-06 | tilt-warning | later, after beta | stake history from BG-01 units and CP-12 ledger | AT-BG-06 |

Build rules for BG items follow the milestone rules below: deterministic code does the maths, no model prices or settles on its own, claims follow proof, and a BG item moves to proven only with dated AT-BG evidence on the live surface. Responsible play wording applies to BG-01 and BG-06 from the first build: warn and pause, never shame, never promise recovery of losses.


## Post-launch milestone: GPT-6.3 Astra engine verifier, approved 18 Dec 2026

Recorded 18 Dec 2026, 20:43 to 20:44 WAT, beside the parity and betting-gap milestones. The parity count, the betting-gap count and the beta checklist count do not change. Gemini is the primary model now. The switch to ChatGPT comes later. This work starts after launch, so the admin milestone seed carries it as phase later, status planned, seed id astra-engine-verifier, editable in admin like the other milestones. No build is part of this record.

Sequence: first replay past boards offline and measure how often the verifier flags a real error against how often it flags a sound pick. Next run it in shadow beside the live board, writing audit rows and correction proposals that change nothing users see. Only after that evidence is reviewed does a correction reach the board, and then only through the deterministic gates. A wrong pick, for example a selected market at 15.00 odds that the story and claimed confidence do not support, is corrected or withheld before users see it.

| ID | Seed id | Phase | Depends on | Acceptance |
|---|---|---|---|---|
| ASTRA-01 | astra-engine-verifier | later, post-launch | launched board pipeline, audit row store, deterministic gate suite, model access terms and cost check at build time | AT-ASTRA-01 in the PRD |

Build rules for this milestone: every correction writes an audit row with fixture, original pick, corrected pick or No bet, reason, evidence, model name and version, time in WAT and gate outcome. Every correction proposes a prevention fix for review, and no proposal changes engine rules by itself. Deterministic gates and tests decide the final board. The verifier never verifies itself. Tests for the verifier are written apart from the verifier, and a disagreement between the verifier and a deterministic gate is resolved in favour of the gate and recorded.

## Build rules per milestone

1. Terms and licence check before adapter work on any new bookmaker route. Record the check with date and source.
2. Deterministic code books and verifies. A model may parse plain words into edit operations. It never mints, prices or settles on its own.
3. Identity is exact market name plus specifier plus outcome, never market id. Ambiguous matches drop with a named reason. No guessing.
4. Every conversion result shows converted count, skipped selections with reasons, changed markets, source and target odds and a partial flag. Failed targets are not charged.
5. Pair fixtures replay in CI before merge. A route joins the supported list only after its fixtures pass.
6. No bookmaker passwords are asked for or stored. Keys are hashed at rest, webhook signatures verified, rate limits per IP, account and key.
7. Claims follow proof: proven count wording only, calibration with sample and period, empty proof slots do not render.

## QA gates

Test first for new logic, separate reviewer writes new tests, affected suite during work, full suite flags off and on before merge, weaken scan and writing scan on the diff, merge only on exact head green, then live sync and proof on the surface the user opens. A milestone moves to proven only with dated acceptance evidence for its AT-CP test. Known suite failures are triaged with owner and date, never hidden and never used to weaken a gate.

## Risks named

Bookmaker terms may block routes rivals appear to use. Rival counts and limits conflict on their own pages, so parity targets are functions, not claimed numbers. Coverage growth to 19 then 61 bookmakers is the longest pole and the easiest place to overclaim, so CP-48 guardrail applies at every release.

## Operator architecture, approved 17 Dec 2026

The app on the Hetzner VPS is the runtime. It serves users, board, payments and the Intercom widget around the clock, and it must keep working if the operator agent is offline. Muse for Business is the operator, not the runtime. It manages the VPS through Coolify and SSH: deploys, restarts, logs, health checks, rollback preparation and incident triage. Board generation and payments stay deterministic code.

Approval gates: nothing publishes, sends or spends without Peter approval. Safe known fixes, such as restarting a crashed service, may be pre-approved as written rules. Code changes, refunds, cancellations, data deletion and spend stop for approval. Cancellation is support-chat only, per Decision 48.

Intercom is the support desk, connected by API or custom connector, since it is not a listed Muse business connector. Flow: user chats, operator reads chat plus account, payment and board status, drafts reply and action, Peter approves or edits, only then the reply sends. Top tier gets an instant alert and draft. Other tiers reply within 4 working hours. Auto-send stays off at launch. After 30 days of clean drafts, narrow auto-replies for simple approved answers may be considered.

Reporting channels, recommendation: Telegram first for instant operator alerts, because the bot and delivery proof already exist and it costs nothing. WhatsApp second for board delivery to Peter, already proven, but business API rules and template approval make it a poor general alert bus. Slack third, only if a team forms: good threads and search, but a new account, new habits and possible per-seat cost for one operator today. Email stays the record for receipts and daily summaries. Web push from the admin dashboard is a later addition, useful on Peter phone, but it needs HTTPS, service worker and permission handling, so it does not block launch.

Admin heartbeat: server-sent events from the admin UI, one tick per second, session required. Each tick carries time, build id, counts and checks for server, board, payments mode and Intercom connection state. SSE beats WebSocket here because the stream is one-way, reconnects on its own and needs no new dependency. Polling stays the fallback. Instant notifications ride Telegram first, then WhatsApp, then email. Health checks: Coolify container health every 30 seconds, public /health, board bundle age, payment webhook success, Intercom API reachability once connected. A missed heartbeat for 5 seconds shows red in admin and alerts Telegram. Secrets live in Coolify secrets and Secure Vault only, never in code, chat or logs.
