# Chat agent (beta slice 3)

Localhost first, $0 spend. Mock or recorded providers in tests. Real
Gemini and DeepSeek adapter shape sits behind env config
(`createProvidersFromEnv`); without an authorised key no network call
is made and template answers still work.

## Rules in code

- Billing before AI: `billing.check` runs before any model call, tool
  or quota charge. Forged payment text never grants entitlement.
- Template first (Q06): lookups, explanations, quota, education and
  typed pricing answer from the daily bundle with no model call.
  Route log records every route without raw personal data.
- Numbers from the bundle only. Ungrounded model numbers are refused.
- Gemini Helium default for user chat at medium thinking, Flash-Lite labelled fallback only on 429, 503 or timeout, DeepSeek last with personal data stripped.
  Personal data is stripped before fallback: email plain and
  obfuscated, Nigerian and international phone, name introductions,
  account, BVN, NIN and credential shapes. Fallback route is logged.
- Confirm card before money or quota action (Q48): server-rendered
  summary, single-use token bound to the action hash and the user
  tier, 5 minute expiry, hash re-checked at execution.
- Tier quotas and delays from `backend/chat-tiers`: Free Trial no
  chat, JJC 60s, Obong Owo 10s, Odogwu instant. Token ceilings per
  tier and an honest spend receipt (Q50).
- Priority queue lanes by tier with aging so low lanes cannot starve;
  position and ETA shown (D19). Delay is server stamped on first
  sight of a request; a caller supplied enqueue time is never trusted.
- Independent review hardening: billing must return exact true and a
  matching tier when it reports one, and a billing error fails closed.
  A model answer charges one query, reserved before the provider call.
  Confirm cards reserve token and quota synchronously, so concurrent
  confirms cannot reuse a card or exceed quota, and each card token
  carries a nonce. Caller slip legs are rebuilt from bundle picks or
  refused, so forged fixture, market or odds never reach a tool card.
  Stream replay returns copies, clamps the resume sequence and binds
  to the owner when a user id is supplied. Tool tokens bind user,
  tool and expiry. Safe rendering allows internal paths only, never
  protocol-relative or attribute-injected links.

## Item map

| Item | Where |
|---|---|
| D1 natural language ticket | `build_ticket` intent, bundle picks by EV, confirm card |
| D2 split | `splitSlip`, confirm card |
| D3 edit or swap | `swapLeg`, story-aligned only, reprice from bundle alt market |
| D4 understand picks | `explain_pick` from bundle probability, EV, story, rationale |
| D6 reshape verbs | `reshapeSlip`: combine, shuffle-eligible, remove-risky, trim, change-markets |
| D9 screenshot import | `importScreenshot` plus Q49 validator, image deleted, hash only kept |
| D10 X paste import | `parsePasteImport`, paste or screenshot wording, no direct X claim |
| D11 typed picks per bookmaker | bundle `bookmakerPrices`, unknown stated as not priced |
| D12 strategy search | deferred shape with research cost preview, no execution |
| D19 priority queue | tier lanes, aging, position and ETA |
| D25 research coverage | coverage labels per pick, gaps stated |
| Q05 fallback strip and log | strip proof tests, route log |
| Q06 template-first routing | intent router, model only for free text |
| Q45 eval harness | `eval/pidgin-synthetic-300.json`, 300 synthetic cases, not human reviewed |
| Q46 safe rendering | `renderSafe`: escape, strip images, external and script links |
| Q47 OWASP LLM mapping | `OWASP_MAP` LLM01 to LLM10 with control and test per row |
| Q48 confirmation integrity | hash-bound single-use expiring token |
| Q49 screenshot pipeline | strict schema, low-confidence legs flagged, image deleted |
| Q50 token ceilings, spend receipt | `TOKEN_CEILINGS`, receipt on every answer |
| Q51 disclosure, export, delete, model card | `DISCLOSURE`, `MODEL_CARD`, export and delete methods |
| Q52 capability broker, red team | scoped short-lived tool tokens, forged payment rejected and logged |
| Q87 chat UX | streaming with resume by sequence, tool cards, quick replies, cost preview, degraded banner distinct from quota banner, no optimistic money UI |
| Q117 education and scope limiter | accumulator variance explainer, off-topic refusal template |
| F Gemini, F DeepSeek | `createProvidersFromEnv` over `llm-adapters` |

## Gated, with owner

- Paid no-training AI tier: gated on spend decision. Owner: Peter.
- Live Gemini or DeepSeek proof: gated on an authorised key through
  Secure Vault. Owner: Peter. Mock and recorded-shape proof only here.
- Counsel-final AI transparency text: gated on counsel. Owner: Peter.
- Human-reviewed eval set toward 300+: synthetic seed only here.
  Owner: beta ops review pass.
- Signed bundle feed wiring into this agent: wired locally by the
  board-chat adapter (`app/board-chat`), which verifies the signed
  bundle before chat exists and fences codes by tier read model.
  Live feed delivery is gated. Owner: deploy slice.

## Tests

Targeted only: `node --test tests/chat-agent.test.mjs
tests/chat-agent-reviewer.test.mjs
tests/chat-agent-independent-review.test.mjs` from `app/`. The
reviewer files are adversarial passes, kept separate from builder
tests.
