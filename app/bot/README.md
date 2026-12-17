# GOAT AI Telegram bot - skeleton (Phase 1 foundations)

Local-only skeleton. **No token, no live bot, no accounts, no spend.**
Payments and launch remain gated (counsel/company/Paystack/Bachs).

## Shape
- `src/config.js` - token from env at deploy (Secure Vault route); absent/malformed = stub mode; token never logged or summarised.
- `src/commands.js` - `/start /help /today /slips /convert /account /support`; no invented picks/codes/wins; 18+ carried. `/convert` shows the leg format and link step, and runs only a caller-injected converter (CP-05). The linked dispatch in `app/public-app/chat-telegram.mjs` owns quota and entitlement.
- `src/billing-gate.js` - **billing verified before any LLM call**: no/expired entitlement or spent quota means the LLM is never invoked. Tiers: Free Trial, JJC, Ọbọñg Owo, Òdógwú.
- `src/rate-limit.js` - per-user limiter stub (Upstash in production).
- `src/bot.js` - testable `handle({userId, text})` dispatch; `start()` lazily loads grammY and refuses without a token.

## Run tests
`node --test` (zero install needed; grammY is only imported by `start()`).

## Linked account (local proof)
- `src/linked.js` - thin wrapper over the shared public-app
  chat/Telegram service (`app/public-app/chat-telegram.mjs`), so web
  and Telegram share one account, entitlement, quota counter and
  history. `/link CODE` confirms identity, `/account` shows plan and
  quota left, `/history`, `/status JOB`, `/unlink` work; unlinked or
  wrong Telegram users are rejected before any AI call. Paused or
  self-excluded owners keep only `/help` and `/unlink`. Tier delay
  queues the answer (JJC 60s, Obong Owo 10s, Odogwu instant).

## Later phases
Signed-bundle consumer for /today + /slips, Clerk-linked identity, real entitlement provider from payments, live conversion adapters, webhook deploy. Conversion quota charged on any attempt (decided); the linked `/convert` command enforces it locally (CP-05, docs/TELEGRAM-CONVERT-CP05-2026-12-18.md).
