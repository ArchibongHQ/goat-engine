# Beta checklist gap coverage, local only

Built 16 Dec 2026 WAT, localhost first, $0 spend. The checklist matrix
(274 = 30 proven + 215 built local + 29 gated; direct PR coverage 150;
no refill PR yet 65) leaves 65 items without direct PR coverage. Payments
slice 2 owns 19 and admin slice 5 owns 21. This pack covers the other 25.
It does not duplicate the auth, chat, board, ops or UX slice PRs: it reuses
app/checklist-closeout and app/qqueue helpers and adds only the missing
local wiring, tests and this map. Nothing here is live proof. No vendor is
called, no money moves, no secret is used. Gated parts name their gate only.

Run: node --test app/tests/beta-gaps.test.mjs app/tests/beta-gaps-review.test.mjs (27 tests)

Independent review (16 Dec 2026 WAT) added adversarial tests for tier
fence, consent, webhook replay, custody, sandbox attestation, watchdog,
boundary, cohort, quota and claims escapes, with the smallest fixes in
gaps.mjs and the qqueue webhook guard. Still local only, no live proof.

| Matrix id | Item | Local evidence | Next live step or gate |
|---:|---|---|---|
| 105 | Promise 16: Early report, night-before board | `earlyReportPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | night run scheduling, tier fence, stale labelling |
| 131 | Q14 Harm by design | `harmOrder()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | UI order, explicit lottery acknowledgement, self-exclusion cannot reverse early |
| 137 | Q20 Pricing research in beta plus FX guard | `pricingResearch()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | day-5 questions, consented interviews, quarterly and 10 percent naira-move price review |
| 146 | Q29 Email deliverability | `emailPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | staged DMARC, bounce suppression, one-click unsubscribe; gate: domain (Q02) |
| 154 | Q37 Pass edge cases and single reset clock 00:00 WAT | `nextResetWat()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | stack, upgrade conversion, queue rules, time-travel tests, one entitlement snapshot endpoint |
| 175 | Q58 Webhook hardening and replay simulation | `webhookReplay()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | timestamp window, raw-body hash, constant-time compare, redacted payload replay in CI |
| 176 | Q59 Signing-key custody and rotation drill | `custodyDrill()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | gate: HSM or KMS if available, else encrypted offline copies x2, compromise runbook rehearsed |
| 180 | Q63 Conversion adapter sandbox, no-credential-custody attestation, MCP stance | `adapterAttestation()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | isolated adapters, schema grep attestation, no external MCP in subscriber path |
| 191 | Q74 Engine runtime resilience and board watchdog | `boardWatchdog()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | semantic watchdog alert by 06:30 WAT, manual re-run runbook |
| 214 | Q97 One implementation enforced by tooling, shared policy package | `boundaryCheck()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | CI boundary rule, web and bot never touch DB or provider SDKs directly |
| 218 | Q101 Trunk flow, merge queue, automated releases and changelog | `changelog()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | branch rulesets, Conventional Commits release notes, semantic tags drive deploys |
| 219 | Q102 Lightweight task tracking in GitHub Issues and Projects | `issueSla()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | fixed labels, bug SLA by severity, support reference links to issue |
| 220 | Q103 Money-path tests | `moneyPathPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | billing dispute end-to-end, Pidgin support routing, weakened-test CI flag |
| 221 | Q104 Baseline-gated CI for engine | `baselineGate()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | known failures baseline file, CI fails on any new failure, burn down with owners and dates |
| 225 | Q108 Release checklist and device matrix | `deviceMatrix()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | run matrix on real devices per release candidate |
| 235 | Q118 Re-sequenced delivery | `conversionSpike()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | conversion spike two directions offline, measure before public claim |
| 244 | Umami analytics | `umamiEvent()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | consent-gated live, no tracking before consent |
| 245 | Clarity session insight | `clarityPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | consent-gated script, masking proven |
| 246 | Metabase dashboards | `metabasePlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | metric views as code, Q42 feed dashboards |
| 251 | Cloudflare edge, DNS, WAF, tunnel decision | `edgePlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | Q66 and Q72 checklist proven item by item; gate: domain |
| 255 | Beta cohort: 50 founding users recruited, price lock recorded | `betaCohortPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | founding flag, badge promise 21, support windows staffed |
| 256 | Beta consent: logging, retention and chat evaluation use stated | `betaConsentPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | Q93 beta terms signed at entry |
| 257 | Quota and delay tuning from real beta use | `quotaPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | cost per query by tier Q50, JJC margin checked |
| 258 | Support windows staffed per tier promise | `supportPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | rota, macros Q31, in-window percent measured Q12 |
| 273 | Launch claims pass claims and proof policy | `launchClaimPlan()` in app/beta-gaps/gaps.mjs, tested in app/tests/beta-gaps.test.mjs | Q09 and Q10 evidence linked from every public number |

Status after this pack: built local, in this PR, live proof pending for
every row. A merge alone does not move any checklist line to proven.

