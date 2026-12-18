# GOAT AI public app (local beta)

The subscriber-facing app, built and tested locally end to end. Vendor
accounts exist (Clerk, Neon, Paystack, Bachs, Resend, Upstash, Sentry,
R2, Gemini, DeepSeek); their keys plug in through env at deploy, never
in code. Until then local placeholders run the same flows. No hosting,
no domain, no real money, no subscriber data. Deploy later on Hetzner
Frankfurt with Coolify or Dokploy, after the rebrand name is chosen.

## Run

```bash
cd app/public-app
node server.mjs                              # http://127.0.0.1:8788
GOAT_LOCAL_DB=/tmp/goat-beta-db.json node server.mjs   # persistent local db
node --test --test-concurrency=1 test/*.test.mjs
node e2e-localhost.mjs                             # Peter e2e path, BASE_URL env
```

## Beta ready locally

- Account: register (18+ declaration required), sign in, sign out,
  session tokens stored hashed, passwords scrypt-hashed. Local
  placeholder for Clerk (`/api/auth/*`).
- Payments: hosted-checkout shape for Paystack and Bachs, exact plan
  prices, JJC local rails only and once per 7 days, entitlement granted
  only by an HMAC-signed webhook, never by a client return. Local
  simulate-success stands in for the provider webhook and is labelled
  as such. No money moves (`/api/payments/*`).
- Database: local JSON-file or in-memory store with users, sessions,
  checkouts, entitlements and audit tables, mirroring the Neon schema.
  Placeholder for Neon (`GOAT_LOCAL_DB`).
- Vendor status: `GET /api/vendors` reports each vendor group as
  configured or local-placeholder, slot names only, never values.
- Home: plans with decided prices, chat delays and quotas.
- Challenge: all five categories daily, one per category, 30-minute
  lock, 5+ floor, daily, weekly and monthly leaderboards. Empty boards
  stay empty, no invented winners.
- Code Hub: compulsory bookmaker, today-only Africa/Lagos, newest
  first, search, report.
- Rewards: participation-only earn, streak ladder, redeem catalogue.
- Dashboard (PRD 8.2): profile, subscription meters with Lagos
  midnight reset, daily report and slip codes with copy from the local
  board feed (real bundle, tier-gated, codes withheld on Free Trial),
  Feeling Lucky WhatsApp-only state, history, settings, help, and
  responsible-betting controls (pause, self-exclude, spend limit, data
  export, delete account). Pause and self-exclude revoke all sessions
  (`/api/dashboard/*`, screen at `#dashboard`).
- Strategy builder (charged research, `#dashboard` card,
  `POST /api/dashboard/strategy-builder`): the user picks a strategy
  (story-first, short-clean, goals-rich, Asian Handicap pivot,
  lottery-labelled), a risk level, a leg count and an optional target
  total odds. The slip is built only from today board selections, one
  leg per fixture, never an Under or GG-No pick, and ships short
  rather than padded. The research balance is charged on a persisted
  ledger for the legs actually built: one unit per leg at low or
  balanced risk, two at high risk. If the balance cannot cover the
  real cost, the build is refused (402), the slip is withheld and
  nothing is charged. Tier variants set the daily balance (Lagos day
  reset), leg cap and unlocked strategies: Free Trial 0 units and no
  strategies, JJC 5 units and 5 legs, Obong Owo 20 units and 10 legs,
  Odogwu 50 units, 20 legs and the labelled lottery strategy. Tier
  comes from the entitlement, never the request body. An idempotency
  key replays the same slip with no second charge. The dashboard
  payload carries the balance, the catalogue and the build history.
- Chat: sign-in required, tier from entitlement only. Billing, then
  capability, then quota, then delay queue, then AI. Free Trial no
  chat; JJC 60s, Obong Owo 10s, Odogwu instant; quotas Free 0+0,
  JJC 10+1, Obong Owo 50+10, Odogwu 200+50 queries plus conversions
  per Lagos day, charged at enqueue. Queued answers land at
  `GET /api/chat/status?id=`, shared history at `/api/chat/history`.
  The prompt is grounded in the tier-fenced board bundle, so the
  model cites today's selections and no-bets and never invents a
  pick. Model answers come from Gemini. Locally, set
  `GEMINI_HELPER_PATH` to the Secure Vault helper script: chat runs
  it as `python3 <helper> chat <model> <prompt>` and parses its one
  JSON line, `{status, model, text, error}`. The credential stays in
  the vault; this process never holds a raw key. A vendor client
  error (for example 400, key not valid) returns
  `aiMode: vendor-error` with `aiStatus` and `aiError`, never a
  placeholder and never a masked fallback. DeepSeek remains the
  fallback for vendor-side failures only, with personal data
  stripped. With neither helper nor key configured, chat stays a
  labelled local placeholder reply.
- Telegram link: start from the web dashboard profile
  (`POST /api/telegram/link-start`, 6-digit code, 10 minutes, stored
  hashed, single use), bot confirms identity with `/link CODE`
  showing account, plan and quotas. Same store, so account, plan,
  quota and history are shared. Unlink and relink work; a Telegram
  account already linked elsewhere is rejected. Five wrong codes in
  10 minutes lock that Telegram account out of linking for 10
  minutes and touch nobody else code. Paused or self-excluded
  owners get no bot account, history, status or chat reads, queued
  jobs are skipped while paused and cancelled on exclusion before
  any AI call, and only `/help` and `/unlink` stay open. Webhook
  `POST /api/telegram/webhook` checks the secret header, dedupes
  update_id, and a kill switch (`GOAT_TELEGRAM_BOT_DISABLED=1`)
  stops the bot without touching the web. Live still needs a bot
  token and webhook secret through Secure Vault plus a public URL.
- WhatsApp parity (CP-29): start linking from the dashboard
  (`POST /api/whatsapp/link-start`, 6-digit code, 10 minutes, stored
  hashed, single use, five wrong codes lock that number for 10
  minutes), then send `/link CODE` on WhatsApp. Status shows the
  number last four only. Telegram and WhatsApp share one bot
  dispatch, account, plan, quota, history and chat jobs. Commands
  on both: `/board`, `/convert`, `/track`, `/account`, `/history`,
  `/status`, `/unlink`, `/help`, plus plain chat. Board reads the
  same tier fenced board as the web. Track watches supplied legs
  for both channels and poll replies name delivery per channel.
  `POST /api/whatsapp/webhook` checks the secret header, dedupes
  the message id, and `GOAT_WHATSAPP_BOT_DISABLED=1` stops only
  this bot. No sender is wired locally, so webhook replies ride
  back marked not sent. Live needs the WhatsApp business account,
  public URL, secret and sender through Secure Vault, template
  approval where required, and a real phone check. See
  `docs/WHATSAPP-PARITY-CP29-2026-12-18.md`.
- Board-chat call site: `server.mjs` imports the board-chat local
  entry (`app/board-chat/src/local-entry.js`) behind the
  `GOAT_BOARD_CHAT_ENABLED` config flag, default off. Flag off, the
  app is unchanged and no bundle sequence is consumed. Flag on
  (`1` or `true` only), the composing caller injects `boardChatDeps`
  (signed envelope, keyring, providers) into `createApp`; missing
  deps, an invalid `GOAT_BOARD_CHAT_SEQUENCE_STORE_PATH`, a tampered
  envelope or a replayed sequence fail closed at composition, before
  any billing check. `POST /api/board-chat` takes identity and tier
  from the verified session entitlement only, never the request
  body, so Free Trial and anonymous callers get no slip codes.
  Enqueue time for the tier delay is stamped by the server, never
  taken from the request body, and a non-boolean `boardChatEnabled`
  override fails closed. Deps cannot redirect the sequence store
  through an env or clock override. Default billing reads the same
  entitlement store as `/api/chat`.
  Fixture codes are synthetic (TEST40, TEST01) and stay labelled
  not real booking codes, not bookable, on every entitled reply
  surface, including model echoes and a Feeling Lucky code with no
  slips; fenced codes are scrubbed in any case. Free Trial and
  anonymous callers never see them.
  Tests: `test/board-chat-call-site.test.mjs` plus the reviewer
  passes in `test/board-chat-call-site-reviewer.test.mjs` and
  `test/board-chat-call-site-review2.test.mjs`.

- First ten minutes (Q84): `GET /api/onboarding` serves the seven
  steps with progress derived from server account state, the 3 and
  10 minute budgets, and the shared billing trust copy. The home
  page renders it as Start here with a link per step.
- PWA and push shape (Q86): `/manifest.webmanifest`,
  `/service-worker.js` and `/icon.svg` make the app installable
  (Defter shell in `refill2.mjs`). The worker caches the shell
  only; every API call is network only, so no private or money
  data is stored by the worker. Push and notification click
  handlers are wired in the worker. `GET /api/push/config` names the gated
  state until an HTTPS origin and VAPID keys land at deploy;
  `POST /api/push/subscribe` stores only the endpoint and public
  keys for a signed-in user. Permission is asked after first
  value, never on first load. Nothing is sent yet.
- Free guest conversion (CP-02): `GET /api/convert/guest` shows
  the cap with no account, 1 free conversion a day on the Lagos
  day. `POST /api/convert/guest` converts one SportyBet slip, as
  legs, to one target bookmaker through the real conversion
  service. No code is minted locally, Betway is link only and
  refused before the cap moves, replays are free, and a second
  run the same day is refused with a sign-up prompt. The visitor
  key is stored only as a day-scoped hash.
- Share card (CP-04): `POST /api/share-card` returns a 1080 pixel
  PNG with the code, games and odds, built statelessly from an
  allowlist in `share-card.mjs`. No account, nothing stored, no
  bookmaker call. Code and odds are as supplied and labelled not
  verified on the card. The home page form shares the file where
  the browser supports it and downloads it where it does not.
- Merge and split (CP-09, CP-10): `POST /api/slip/merge` merges
  2 to 5 supplied slips, removes duplicates, lists conflicts and
  anything skipped with a reason, and caps the result at 50 legs.
  `POST /api/slip/split` splits one supplied slip into balanced
  parts by count, or by target odds with each part marked met or
  not. Stateless, no account, nothing stored, no bookmaker call.
  Legs and odds are as supplied and labelled not verified, and no
  booking code is minted, so code stays null until a live route
  proves it. The home page card runs both tools.
- View and compare (CP-03, CP-06): `POST /api/slip/view` reads a
  supplied slip back in plain text, kick off in Nigerian time and
  status per leg, not supplied where the user gave none.
  `POST /api/slip/compare-odds` puts source and target odds side
  by side per leg and in total, totals on matched legs only,
  unmatched legs named, return on 1,000 naira at both prices.
  Stateless, no account, nothing stored, no bookmaker call, legs
  and odds as supplied and labelled not verified, no code minted.
  The home page card runs both tools.
- Slip photo input (CP-14): `POST /api/slip/photo-text` takes the
  text a phone read from a slip screenshot and reads every
  selection back for confirmation. A leg whose market was not read
  comes back flagged and stays out of the ready legs. A line that
  cannot be read whole is named with the reason, never guessed.
  The booking code and total odds are read where the text carries
  them, and a total that does not match the ready legs is flagged.
  No image reaches the server, no OCR runs here, nothing is stored
  and no code is minted. The home page card runs the tool. All
  five no-account slip tools sit in the guest rate bucket.
- Tipster fan out (CP-23): `POST /api/slip/fan-out` takes one
  supplied slip and returns a pack with a share card payload for
  every listed bookmaker, plus ready to paste Telegram, WhatsApp
  and X text, the X text inside one post. A target list can narrow
  the pack; a bookmaker the product does not list refuses the
  whole pack, so nothing drops in silence. No code is minted: the
  supplied source code rides on its own bookmaker only, every
  other entry says code not minted yet, and Betway stays by link.
  Stateless, no account, nothing stored, no bookmaker call. The
  home page card runs the tool, in the guest rate bucket.
- Margin transparency (CP-26): `POST /api/research/margin` takes
  one market priced at listed bookmakers, as supplied by the
  reader, and ranks the quotes by what the margin costs per
  1,000 naira. Each quote shows its overround, margin percent,
  cost and return per 1,000 naira, and fair probability and fair
  odds per outcome. The method and the source ride in every
  result, and the lines read as a publishable data story. Every
  bookmaker must price the same selections or the pack refuses,
  so margins stay like for like. Stateless, no account, nothing
  stored, no bookmaker call, prices labelled as supplied and not
  verified. The home page card runs the tool, in the guest rate
  bucket.
- Most loaded codes (CP-25): `POST /api/slip/popular` takes
  popular slips as supplied by the reader, each with its
  bookmaker, code, load count and legs, and ranks them most
  loaded first for the morning list. Every slip is labelled an
  other player slip, not a Defter pick, and the label says
  popularity is not a sign a slip will win. Each slip carries
  the CP-23 conversion pack: the supplied source code on its
  own bookmaker only, no code minted for any target, Betway by
  link. Load counts are as supplied and not verified, nothing
  is fetched from a bookmaker list, and the terms check for a
  fetched list is still owed. Stateless, no account, nothing
  stored, no bookmaker call. The home page card runs the tool,
  in the guest rate bucket.
- Supported bookmakers (CP-15, CP-16): `GET /bookmakers` and
  `GET /api/bookmakers/coverage` list every route with convert,
  book, view and track flags that match the wiring today, plus
  the markets that carry over per route, read from the same
  mapping table conversion uses. Only 1x2 carries today. No
  route is live proven, Betway is by link, and the proven
  wording stays 8 bookies plus Betway by link.
- Free Trial conversion preview (Q19): double opt-in
  (`/api/trial/preview/opt-in`, `/confirm`), then one preview at
  `POST /api/trial/conversion-preview`. Per-leg report, no code
  minted, no quota charged, replay with the same idempotency key
  returns the same result, a second preview is refused. Leg
  availability is not checked live; that stays gated on the
  conversion adapters and counsel clearance.
- Help (Q31): `GET /api/help` articles render in the Help section
  with the report-a-problem form (`POST /api/support/report-problem`,
  signed-in only, support tag required).
- Contract gates (Q103, Q109, Q56): money-path contract tests
  replay recorded provider payload shapes against checkout,
  webhook and entitlement (`test/money-path-contract.test.mjs`).
  `GET /api/openapi.json` (auth required) serves the OpenAPI document generated
  from the route table in `openapi.mjs`; `npm run check:openapi`
  fails CI on any drift between the table and `server.mjs`, and
  `npm run scan:bundle` secret-scans the served client assets
  with no allowlist. Both run in App CI and the local CI gate.

## Launch gates remaining

Rebrand name, then logo, CAC registration, Paystack and Bachs live
keys through Secure Vault, Neon migration and RLS verification, Clerk
publishable key, domain, hosting, prize fulfilment, board feed wiring.
Each plugs into the routes already wired and tested here.
- Board feed: `GET /api/board`, `/api/board/slips`, `/api/board/fixtures`
  read the delivered run folder (`GOAT_BOARD_DIR`, else newest
  daily-runs final run). Free Trial sees summary plus strongest clean
  pick, codes gated. Paid entitlement sees slips with SportyBet load
  links and all fixtures with rationale. Missing board returns honest
  empty. Feeling Lucky is never served here, WhatsApp only.

## Vendor wiring (vendors.mjs)

Adapters for Clerk, Neon SQL-over-HTTP, Paystack initialize and verify,
Bachs checkout, Resend, Upstash rate limits, Sentry, R2, Umami, and
Gemini primary with DeepSeek fallback (personal data stripped before
fallback). Configured mode calls the vendor API; unconfigured mode is a
local placeholder with no network call. Tests inject a mock fetch, so
no test touches a vendor. Welcome email sends on register and chat
calls the AI adapter only after billing and tier-delay gates pass;
vendor failures are captured and never break register or chat.
Still deploy-time proof: live test-mode keys through Secure Vault,
Neon migration and RLS, Clerk publishable key, R2 request signing,
Bachs live endpoint confirmation, Clarity and Metabase wiring.
