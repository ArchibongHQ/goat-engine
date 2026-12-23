# GOAT AI user dashboard (local beta)

> Stop-fix marker, 23 December 2026: this second dashboard is not the subscriber dashboard. The canonical dashboard sits inside `app/public-app/` under C-02 and C-03 in `docs/canonical-decisions-2026-12-23.md`. Do not fix or prove subscriber journeys here, and never mistake its tier preview for real entitlement. It archives after a screen by screen port check. Nothing is deleted by this marker.

Standalone subscriber dashboard, built and tested locally end to end.
No hosting, no domain, no real money, no subscriber data, no new
dependencies. Vendor keys plug in through env at deploy, never in code.
Board feed is wired to the delivered daily bundle through the
public-app loader (GOAT_BOARD_DIR or the newest daily run). Telegram
bot, screenshot OCR and X import are honest placeholders. Live scores run by AI search, injected into createApp. Everything that can run locally for real does.

## Run

```bash
cd app/user-dashboard
node server.mjs                    # http://127.0.0.1:8790
node --test test/*.test.mjs        # tests
```

## Screens

- Reports by tier: early report, daily board, all fixtures, 2, 3 and 5
  odds, Goal Rush, specialist, corners (shadow, flag OFF, never ships),
  Feeling Lucky, Free Trial 3 odds code. Tier preview is local only and grants
  nothing. Real entitlement comes from the signed payment webhook in
  the public app.
- Slip codes: save your own code or typed legs, bookmaker compulsory,
  copy button on every saved code. Board codes come from the delivered
  daily bundle on the Board feed screen. No code is ever invented.
- Feeling Lucky: once daily on WhatsApp only. It is never served in
  the app or dashboard, so this screen shows no code and says why.
- Board feed: the delivered daily board, tier-fenced by the same
  loader the public app uses. The Free Trial account sees the
  3 odds slip code one time only, recorded on the local account
  store, and no other code. Paid tiers see slip codes with copy
  buttons. This local beta has one account and no identity proof
  beyond it, and a server restart clears the in-memory reveal
  record. That limit is named, not dressed up as identity proof. No board received is
  an honest empty state, never a hidden board.
- Ticket tools: typed picks parser with per-line errors, split slip
  with balanced parts and even stake, edit or swap a market with odds
  movement, reshape to a target combined odds, strategy search over the
  local catalogue, priority queue ordered by tier then first in first
  out. Screenshot import and X import check the input shape and say the
  provider is not connected. No legs are guessed.
- Live scores: AI search injected as `liveScoresSearch`, sourced results
  only with the not-a-licensed-feed label. No search injected, or no
  query, means unavailable. Nothing is invented.
- Scored performance: empty until scored entries exist, then hit rate
  against claimed confidence, calibration gap and Brier score.
- History: every local action, timestamped in WAT.
- Subscription: query and conversion meters with reset at Lagos
  midnight, chat delay, support window, queue rank, decided prices.
- Profile: display name, email, founding badge slot. The founding
  cohort of 50 is a beta gate, so no badge is granted locally.
- Settings: board alerts, Feeling Lucky alerts, email digest, language.
  Timezone fixed to Africa/Lagos.
- Telegram link: /link flow shape with a 10 minute code and confirm
  step. Same account, tier and quotas once the bot is connected.
- Community: placeholder until the founding cohort opens. No member
  count, posts or wins invented.
- Responsible betting: pause 1 to 90 days, self-exclude 6, 12 or 60
  months with a confirm phrase, spend limits where lowering applies at
  once and raising waits 24 hours, full data export as JSON, delete
  account with a DELETE confirm. Paused or excluded accounts keep
  export, delete, help and responsible controls, and lose reports,
  slips, tools and queue. A pause or exclusion cannot be shortened.
- Help and account menu on every screen.

## API

- `GET /health`, `GET /api/dashboard`, `GET /api/tiers`,
  `GET /api/reports?tier=`, `GET /api/board-feed`,
  `GET /api/feeling-lucky`, `GET /api/live-scores`,
  `GET /api/community`, `GET /api/performance`,
  `GET /api/strategies?q=&risk=`
- `POST /api/responsible/pause`, `/api/responsible/self-exclude`,
  `/api/responsible/limits`, `/api/responsible/check-spend`
- `POST /api/account/export`, `/api/account/delete`
- `POST /api/profile`, `/api/settings`, `/api/tier-preview`
- `POST /api/telegram/link-start`, `/api/telegram/link-confirm`
- `POST /api/slips`, `/api/tools/split`, `/api/tools/edit-swap`,
  `/api/tools/reshape`, `/api/tools/typed-picks`,
  `/api/tools/screenshot-import`, `/api/tools/x-import`
- `POST /api/performance/record`, `/api/queue/enqueue`

Validation fails closed with a named reason. Ticket tool use counts
against the daily meters.

## Launch gates remaining

Rebrand name, then logo, CAC registration, Telegram
bot connection, Clerk and Neon wiring, Paystack and Bachs live keys,
OCR provider, founding cohort, hosting. Each plugs into
the routes already wired and tested here.
