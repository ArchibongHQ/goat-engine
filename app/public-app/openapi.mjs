// Q109 OpenAPI for the public app, generated from the route table
// below. The table is the contract: scripts/check-openapi.mjs
// fails CI when server.mjs serves a route the table misses, or the
// table names a route the server does not serve. auth: public |
// user | webhook. Served at GET /api/openapi.json.
export const PUBLIC_ROUTES = Object.freeze([
  ['GET', '/', 'public', 'App shell page'],
  ['GET', '/challenge', 'public', 'App shell page (Challenge)'],
  ['GET', '/code-hub', 'public', 'App shell page (Code Hub)'],
  ['GET', '/rewards', 'public', 'App shell page (Rewards)'],
  ['GET', '/dashboard', 'public', 'App shell page (Dashboard)'],
  ['GET', '/board', 'public', 'App shell page (Daily Board)'],
  ['GET', '/health', 'public', 'Liveness probe, no subscriber data'],
  ['GET', '/.well-known/security.txt', 'public', 'Security contact, RFC 9116, placeholder until public deploy (Q101)'],
  ['GET', '/pricing', 'public', 'Pricing page from the same tier data as /api/tiers'],
  ['GET', '/explainer/accumulator-variance', 'public', 'Why long accumulators rarely land (page)'],
  ['GET', '/manifest.webmanifest', 'public', 'PWA manifest (Q86)'],
  ['GET', '/service-worker.js', 'public', 'PWA service worker, offline shell and push shape (Q86)'],
  ['GET', '/icon.svg', 'public', 'PWA icon'],
  ['GET', '/app.js', 'public', 'App script, same origin so CSP needs no unsafe-inline (Q56)'],
  ['GET', '/app.css', 'public', 'App style, same origin so CSP needs no unsafe-inline (Q56)'],
  ['GET', '/api/openapi.json', 'user', 'This OpenAPI document, auth required (Q109)'],
  ['GET', '/api/onboarding', 'public', 'First ten minutes steps, progress and billing trust copy (Q84)'],
  ['GET', '/api/flags', 'public', 'Evaluated feature flag booleans for the caller, no rollout detail'],
  ['GET', '/api/help', 'public', 'Help articles and support tags (Q31)'],
  ['POST', '/api/support/report-problem', 'user', 'Report a problem, opens a support thread with a reference (Q31, CP-18)'],
  ['GET', '/api/support/threads', 'user', 'Own support threads with references and messages (CP-18)'],
  ['POST', '/api/support/threads/reply', 'user', 'Add a message to an own support thread (CP-18)'],
  ['POST', '/api/support/threads/satisfaction', 'user', 'Close or reopen an own support thread (CP-18)'],
  ['GET', '/api/explainer/accumulator-variance', 'public', 'Accumulator variance explainer (Q117)'],
  ['GET', '/api/vendors', 'public', 'Vendor slot status, names only, never values'],
  ['GET', '/api/analytics/clarity-config', 'public', 'Clarity public config: enabled flag and project identifier only when configured, tag loads only after analytics consent'],
  ['GET', '/api/auth/recovery', 'public', 'Account recovery: Clerk sign-in method first, support identity proofing fallback (C-27)'],
  ['POST', '/api/auth/recovery/request', 'public', 'Recovery intake reference, generic reply, contact hashed, grants nothing (C-27)'],
  ['POST', '/api/auth/register', 'public', 'Register local beta account, 18+ declaration required'],
  ['POST', '/api/auth/login', 'public', 'Sign in'],
  ['GET', '/api/auth/clerk-config', 'public', 'Clerk page config: publishable key only when configured, social phone username strategies, missing env names only'],
  ['POST', '/api/auth/clerk-session', 'public', 'Exchange verified Clerk session JWT for app session, Free Trial provisioned once, no chat'],
  ['POST', '/api/auth/logout', 'user', 'Sign out'],
  ['POST', '/api/auth/legal-accept', 'user', 'Accept current legal version'],
  ['POST', '/api/auth/telegram/link-token', 'user', 'Retired, returns 410: use POST /api/telegram/link-start and send the code from inside Telegram (SEC-014)'],
  ['POST', '/api/auth/telegram/redeem', 'public', 'Retired, returns 410: a caller-supplied Telegram identifier is never bound (SEC-014)'],
  ['POST', '/api/auth/telegram/unlink', 'user', 'Unlink Telegram'],
  ['GET', '/api/telegram/parity', 'webhook', 'Bot parity read, shared secret header'],
  ['POST', '/api/internal/board-identity', 'webhook', 'Internal board identity publish, server to server, x-board-identity-secret header, identity fields only with booking code stripped'],
  ['GET', '/api/auth/me', 'user', 'Current user and entitlement'],
  ['POST', '/api/payments/checkout', 'user', 'Start checkout, entitlement by webhook only'],
  ['POST', '/api/payments/webhook', 'webhook', 'Signed provider webhook, only path that grants'],
  ['POST', '/api/payments/simulate-success', 'public', 'Local placeholder webhook stand-in, absent in production'],
  ['POST', '/api/payments/verify-reference', 'user', 'Verify hosted checkout return with provider'],
  ['GET', '/api/payments/entitlement', 'user', 'Entitlement snapshot'],
  ['POST', '/api/premium/freeze', 'user', 'Freeze Premium subscription from verified session entitlement only'],
  ['POST', '/api/premium/merch/claim', 'user', 'Claim Premium merch from verified session entitlement only'],
  ['POST', '/api/admin/premium/merch/fulfil', 'user', 'Fulfil Premium merch, verified admin role only'],
  ['GET', '/api/board', 'public', 'Daily board fenced by tier'],
  ['GET', '/api/board/slips', 'public', 'Daily slips fenced by tier'],
  ['GET', '/api/board/fixtures', 'public', 'Daily fixtures fenced by tier'],
  ['GET', '/api/tiers', 'public', 'Tier policies and exact prices'],
  ['POST', '/api/chat', 'user', 'Assistant query, billing and quota checked before AI'],
  ['GET', '/api/chat/status', 'user', 'Queued chat answer status'],
  ['GET', '/api/chat/history', 'user', 'Own chat history'],
  ['POST', '/api/telegram/link-start', 'user', 'Start Telegram linking from dashboard'],
  ['POST', '/api/telegram/unlink', 'user', 'Unlink Telegram from dashboard'],
  ['GET', '/api/telegram', 'user', 'Telegram link status'],
  ['POST', '/api/telegram/webhook', 'webhook', 'Telegram bot webhook, secret header'],
  ['POST', '/api/board-chat', 'public', 'Board chat, tier from session entitlement only'],
  ['GET', '/api/challenge/categories', 'public', 'Challenge categories and prize multipliers'],
  ['POST', '/api/challenge/submit', 'user', 'Submit Challenge slip, tier derived from server entitlement only (SEC-013)'],
  ['GET', '/api/challenge/leaderboard', 'public', 'Challenge leaderboard, scored from exact scored records, pending stays pending (B51)'],
  ['GET', '/api/challenge/status', 'user', 'Own Challenge settlement status from scored records (B51)'],
  ['GET', '/api/code-hub/categories', 'public', 'Code Hub categories'],
  ['GET', '/api/code-hub', 'public', 'Today codes, newest first'],
  ['POST', '/api/code-hub', 'user', 'Share a code, bookmaker compulsory'],
  ['POST', '/api/code-hub/report', 'user', 'Report a shared code'],
  ['GET', '/api/rewards', 'public', 'Streak ladder, redeem catalogue, earn rules'],
  ['POST', '/api/rewards/earn', 'user', 'Earn loyalty points'],
  ['GET', '/api/rewards/account', 'user', 'Own points balance, streak and redeem catalogue (CP-28)'],
  ['POST', '/api/rewards/redeem', 'user', 'Redeem points by catalogue rules, replay debits nothing twice (CP-28)'],
  ['GET', '/api/dashboard', 'user', 'Dashboard: profile, meters, reports, slips, history'],
  ['GET', '/api/dashboard/bankroll', 'user', 'Bankroll ledger entries and summary, never holds money (CP-12)'],
  ['POST', '/api/dashboard/bankroll', 'user', 'Log a placed code, stake and odds (CP-12)'],
  ['POST', '/api/dashboard/bankroll/settle', 'user', 'Record a settled result, profit and ROI follow (CP-12)'],
  ['POST', '/api/dashboard/bankroll/delete', 'user', 'Delete an own bankroll entry (CP-12)'],
  ['GET', '/api/dashboard/personal-records', 'user', 'Personal records from own settled history: profit, return on stakes, best and worst markets, closing line value, sample size, honest empty state (BG-04)'],
  ['POST', '/api/dashboard/guardrails', 'user', 'Ledger-fed bankroll and tilt guardrails from own settled history and saved limits, caller sends only a planned stake (BG-01, BG-06)'],
  ['POST', '/api/dashboard/strategy-builder', 'user', 'Build strategy slip, charged on research ledger'],
  ['GET', '/api/dashboard/settings', 'user', 'Read settings'],
  ['POST', '/api/dashboard/settings', 'user', 'Update settings'],
  ['POST', '/api/dashboard/pause', 'user', 'Pause account'],
  ['POST', '/api/dashboard/self-exclude', 'user', 'Self-exclude, cannot be reversed early'],
  ['GET', '/api/dashboard/export', 'user', 'Export own data'],
  ['DELETE', '/api/dashboard/account', 'user', 'Delete account'],
  ['GET', '/api/dashboard/conversations/export', 'user', 'Export own conversations'],
  ['DELETE', '/api/dashboard/conversations', 'user', 'Delete own conversations'],
  ['GET', '/api/billing/how-it-works', 'public', 'How billing works, before payment'],
  ['POST', '/api/billing/webhook/{provider}', 'webhook', 'Signed billing webhook per provider rail'],
  ['GET', '/api/billing/subscription', 'user', 'Subscription screen'],
  ['GET', '/api/billing/snapshot', 'user', 'Billing snapshot'],
  ['GET', '/api/billing/audit', 'user', 'Own billing audit events'],
  ['GET', '/api/billing/pending', 'user', 'Pending payment screen by reference'],
  ['POST', '/api/billing/checkout', 'user', 'Start billing checkout on a rail'],
  ['GET', '/api/push/config', 'public', 'Web push config and gated state (Q86)'],
  ['POST', '/api/push/subscribe', 'user', 'Store a web push subscription shape (Q86)'],
  ['DELETE', '/api/push/subscribe', 'user', 'Remove a web push subscription (Q86)'],
  ['GET', '/api/lifecycle-alerts', 'user', 'Own lifecycle consent, pending reminders, mock outbox (Q32)'],
  ['POST', '/api/lifecycle-alerts/consent', 'user', 'Consent to lifecycle reminders on one channel (Q32)'],
  ['POST', '/api/lifecycle-alerts/unsubscribe', 'user', 'Unsubscribe from lifecycle reminders (Q32)'],
  ['POST', '/api/trial/preview/opt-in', 'user', 'Retired, returns 410: trial value is the 3 odds code one time only (C-19)'],
  ['POST', '/api/trial/preview/confirm', 'user', 'Retired, returns 410: trial value is the 3 odds code one time only (C-19)'],
  ['POST', '/api/trial/conversion-preview', 'user', 'Retired, returns 410: no preview value beside the one trial code (C-19)'],
  ['GET', '/community', 'public', 'Read-only announcements page'],
  ['GET', '/never', 'public', 'Never list page, unsigned draft'],
  ['GET', '/api/community/announcements', 'public', 'Read-only announcements'],
  ['GET', '/api/never-list', 'public', 'Never list, unsigned draft'],
  ['GET', '/referral', 'public', 'Referral page'],
  ['GET', '/cancel', 'public', 'Cancel information page'],
  ['GET', '/trust', 'public', 'Trust pages index, 18+ gate and draft legal status (CP-17)'],
  ['GET', '/responsible-play', 'public', 'Responsible play, warning signs, pause and self-exclusion (CP-17)'],
  ['GET', '/terms', 'public', 'Terms page, draft legal text labelled draft (CP-17)'],
  ['GET', '/privacy', 'public', 'Privacy page, draft legal text labelled draft (CP-17)'],
  ['GET', '/refunds', 'public', 'Refunds and credit rules page (CP-17)'],
  ['GET', '/api/trust', 'public', 'Trust page list, age gate and help line status (CP-17)'],
  ['GET', '/record', 'public', 'Public scored record, misses included, interim claim (CP-07, CP-20)'],
  ['GET', '/api/record', 'public', 'Scored days, hit rate against claimed confidence, calibration bands (CP-07, CP-20)'],
  ['GET', '/live-scores', 'public', 'Live scores page'],
  ['GET', '/api/live-scores', 'public', 'Live scores state'],
  ['GET', '/api/billing/cancel-info', 'public', 'How cancellation works'],
  ['GET', '/api/ticket/fixtures', 'user', 'Ticket tool fixtures, paid plan only'],
  ['GET', '/api/ticket/bundle-contract', 'user', 'Ticket bundle contract, paid plan only'],
  ['GET', '/api/ticket/screenshot-import', 'user', 'Screenshot import shape, paid plan only'],
  ['POST', '/api/ticket/preview', 'user', 'Ticket tool preview, paid plan only'],
  ['POST', '/api/ticket/execute', 'user', 'Ticket tool execute, paid plan only'],
  ['GET', '/api/trial', 'user', 'Free Trial status'],
  ['POST', '/api/trial/start', 'user', 'Start the Free Trial: Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.'],
  ['GET', '/api/referral', 'user', 'Own referral state'],
  ['POST', '/api/referral/claim', 'user', 'Record a pending referral claim before a first paid pass; claim alone grants no days'],
  ['GET', '/api/founding', 'user', 'Founding member state'],
  ['POST', '/api/billing/cancel', 'user', 'Cancel request opens a support thread with structured reason, no self-serve cancel (C-20)'],
  ['POST', '/api/billing/credit-claim', 'user', 'Credit claim thread by receipt reference and reason, deduped, entitlement untouched (C-20)'],
  ['POST', '/api/convert/fan-out', 'user', 'Convert a code across bookmakers'],
  ['GET', '/api/bookmakers/wall', 'public', 'Bookmaker wall with conversion routes'],
  ['GET', '/api/bookmakers/coverage', 'public', 'Supported bookmakers, per route flags and market carry over (CP-15, CP-16)'],
  ['GET', '/bookmakers', 'public', 'Supported bookmakers page (CP-15, CP-16)'],
  ['GET', '/api/convert/guest', 'public', 'Guest conversion cap for today, no sign up (CP-02)'],
  ['POST', '/api/convert/guest', 'public', 'One free guest conversion a day, no sign up (CP-02)'],
  ['POST', '/api/share-card', 'public', 'Shareable slip PNG, code and odds as supplied, not verified (CP-04)'],
  ['POST', '/api/slip/merge', 'public', 'Merge supplied slips, duplicates and conflicts listed, no code minted (CP-09)'],
  ['POST', '/api/slip/split', 'public', 'Split a supplied slip by count or target odds, no code minted (CP-10)'],
  ['POST', '/api/slip/view', 'public', 'View a supplied slip as readable text with kick off and status (CP-03)'],
  ['POST', '/api/slip/compare-odds', 'public', 'Source and target odds side by side, unmatched legs named (CP-06)'],
  ['POST', '/api/slip/photo-text', 'public', 'Read slip photo text back for confirmation, unread lines named, no code minted (CP-14)'],
  ['POST', '/api/slip/fan-out', 'public', 'Tipster fan out pack: share card per listed bookmaker plus Telegram, WhatsApp and X text, no code minted (CP-23)'],
  ['POST', '/api/research/margin', 'public', 'Margin transparency: supplied prices ranked by margin cost per 1,000 naira, method and source stated (CP-26)'],
  ['POST', '/api/slip/popular', 'public', 'Most loaded codes of the day from supplied slips, ranked by supplied loads, labelled other players slips, no code minted (CP-25)'],
  ['POST', '/api/slip/best-price', 'user', 'Best price before booking: per book table from the slip on screen or pasted bundle or conversion data only, best flagged, stale labelled, break even move, signed in only (BG-03)'],
  ['POST', '/api/bonus/real-value', 'public', 'Bonus real value calculator: supplied terms, turnover, expected clearing cost and terms that cut the value (BG-05)'],
  ['POST', '/api/guardrail/tilt-check', 'public', 'Tilt warning: supplied recent stakes and results, stake jump and loss chase check with a pause prompt, nothing stored (BG-06)'],
  ['POST', '/api/guardrail/bankroll', 'public', 'Bankroll guardrail: supplied bankroll, unit size, daily loss limit and cool off prompt, nothing stored (BG-01)'],
  ['GET', '/api/convert/fan-out/job', 'user', 'Conversion fan-out job status'],
  ['POST', '/api/convert/fan-out/job', 'user', 'Start conversion fan-out job'],
  ['POST', '/api/live-scores/track', 'user', 'Track a fixture for live scores'],
  ['POST', '/api/live-scores/watch', 'user', 'Watch supplied legs for tracking alerts (CP-11)'],
  ['GET', '/api/live-scores/watches', 'user', 'List own tracking watches and alerts (CP-11)'],
  ['POST', '/api/live-scores/unwatch', 'user', 'Stop a tracking watch (CP-11)'],
  ['POST', '/api/live-scores/poll', 'user', 'Poll watches and raise new tracking alerts (CP-11)'],
  ['GET', '/api/v1/capabilities', 'public', 'Public API capabilities catalog (CP-35)'],
  ['GET', '/api/v1/bookmakers', 'public', 'Public API bookmakers catalog (CP-35)'],
  ['GET', '/api/v1/openapi.json', 'public', 'Public API OpenAPI document (CP-35)'],
  ['GET', '/api/v1/keys', 'user', 'List own API keys, prefixes only (CP-35)'],
  ['POST', '/api/v1/keys', 'user', 'Mint an API key, secret shown once (CP-35)'],
  ['DELETE', '/api/v1/keys', 'user', 'Revoke an own API key (CP-35)'],
  ['POST', '/api/v1/convert', 'user', 'Convert supplied legs with an API key and idempotency key (CP-35)'],
].map(([method, path, auth, summary]) => Object.freeze({ method, path, auth, summary })));

// Lane1791: the one internal route carries its exact server
// shape. Header name only, never a secret value. Identity fields
// only: a code, shareCode, or loadUrl field refuses by name
// board_identity_code_forbidden, because the booking code is
// stripped before the request is made. Responses are the exact
// answers server.mjs and publishBoardIdentity return.
// Lane1818: built fresh on every call. A shared object let one
// caller mutate the contract for every later build in the process.
function boardIdentityOperation() {
  const hashOrNull = { anyOf: [
    { type: 'string', pattern: '^[0-9a-f]{64}$' },
    { type: 'null' },
  ] };
  return {
  parameters: [{
    name: 'x-board-identity-secret', in: 'header', required: true,
    description: 'Shared secret header, name only. The value comes '
      + 'from the secure vault through the environment at deploy '
      + 'and is never documented, logged, or returned. Deployed '
      + 'mode with the secret unset refuses every call.',
    schema: { type: 'string', minLength: 1 },
  }],
  requestBody: {
    required: true,
    content: { 'application/json': { schema: {
      type: 'object', additionalProperties: false,
      required: ['boardDate', 'status', 'generationId', 'category',
        'codeHash', 'legIdentityHash', 'legIdentityHashLimit',
        'legCount', 'combinedOdds'],
      properties: {
        boardDate: { type: 'string', format: 'date',
          pattern: '^\\d{4}-\\d{2}-\\d{2}$',
          minLength: 10, maxLength: 10 },
        status: { type: 'string',
          enum: ['coded', 'withheld', 'empty', 'unknown',
            'identity_unbound'] },
        generationId: { anyOf: [
          { type: 'string', minLength: 1, maxLength: 200 },
          { type: 'null' },
        ] },
        category: { type: 'string', enum: ['three_odds'] },
        codeHash: { ...hashOrNull,
          description: 'Hash of the code, never the code itself. '
            + 'Coded days carry the 64 lower case hex hash, '
            + 'other days null.' },
        legIdentityHash: { anyOf: [
          { type: 'string', pattern: '^[0-9a-f]{64}$' },
          { type: 'null' },
        ] },
        legIdentityHashLimit: { type: ['string', 'null'],
          enum: ['leg_hash_unproven_stripped_slip',
            'registry_leg_hash_absent', null] },
        legCount: { type: ['integer', 'null'],
          minimum: 1, maximum: 50 },
        combinedOdds: { type: ['number', 'null'],
          exclusiveMinimum: 0 },
        legTuples: { anyOf: [
          { type: 'array', minItems: 1, maxItems: 50,
            items: { type: 'array', minItems: 4, maxItems: 4,
              prefixItems: [
                { type: 'string', minLength: 1, maxLength: 500 },
                { type: 'string', minLength: 1, maxLength: 500 },
                { type: 'string', maxLength: 500 },
                { type: 'string', minLength: 1, maxLength: 500 },
              ],
              items: false } },
          { type: 'null' },
        ],
          description: 'Event, market, specifier, outcome tuples. '
            + 'Event, market, and outcome are non empty, specifier '
            + 'may be empty. Tuple count must equal legCount, a '
            + 'rule plain JSON Schema cannot express, so the server '
            + 'refuses a mismatch. Recomputed server side, never '
            + 'trusted alone.' },
      },
      allOf: [
        { if: { properties: { status: { const: 'coded' } },
            required: ['status'] },
          then: { properties: {
            generationId: { type: 'string', minLength: 1,
              maxLength: 200 },
            codeHash: { type: 'string',
              pattern: '^[0-9a-f]{64}$' },
            legCount: { type: 'integer', minimum: 1, maximum: 50 },
          },
          anyOf: [
            { properties: {
              legIdentityHash: { type: 'string',
                pattern: '^[0-9a-f]{64}$' },
              legIdentityHashLimit: { type: 'null' } } },
            { properties: {
              legIdentityHash: { type: 'null' },
              legIdentityHashLimit: { type: 'string',
                enum: ['leg_hash_unproven_stripped_slip',
                  'registry_leg_hash_absent'] } } },
          ] } },
        { if: { properties: { status: { enum: ['withheld',
              'empty', 'unknown', 'identity_unbound'] } },
            required: ['status'] },
          then: { properties: {
            codeHash: { type: 'null' },
            legIdentityHash: { type: 'null' },
            legIdentityHashLimit: { type: 'null' },
            legCount: { type: 'null' },
            combinedOdds: { type: 'null' },
            legTuples: { type: 'null' },
          } } },
      ],
    } } },
  },
  responses: {
    200: { description: 'Identity recorded, or exact republication '
      + 'with recorded false. Body carries ok, recorded, status, '
      + 'reason, boardDate, and mismatch false. No code is returned.',
      content: { 'application/json': { schema: {
        type: 'object', additionalProperties: false,
        required: ['ok', 'recorded', 'status', 'reason',
          'boardDate', 'mismatch'],
        properties: {
          ok: { const: true },
          recorded: { type: 'boolean' },
          status: { type: 'string', enum: ['coded', 'withheld',
            'empty', 'unknown', 'identity_unbound'] },
          reason: { type: ['string', 'null'], enum: [null,
            'board_withheld', 'three_odds_empty',
            'board_unavailable', 'board_identity_unbound'] },
          boardDate: { type: 'string', format: 'date',
            pattern: '^\\d{4}-\\d{2}-\\d{2}$',
            minLength: 10, maxLength: 10 },
          mismatch: { const: false },
        } } } } },
    400: { description: 'invalid_json: body is not valid JSON, or '
      + 'body is over 65536 characters',
      content: { 'application/json': { schema: {
        type: 'object', additionalProperties: false,
        required: ['error'],
        properties: { error: { const: 'invalid_json' } } } } } },
    401: { description: 'board_identity_auth_required: secret '
      + 'header missing or wrong, or secret unset in deployed mode',
      content: { 'application/json': { schema: {
        type: 'object', additionalProperties: false,
        required: ['ok', 'error'],
        properties: { ok: { const: false },
          error: { const: 'board_identity_auth_required' } } } } } },
    422: { description: 'Refused and nothing recorded, plain '
      + 'reason named. An empty body parses as an empty object '
      + 'and reaches this refusal as board_identity_malformed. '
      + 'Full reason set: board_identity_code_forbidden, '
      + 'board_identity_malformed, board_identity_mismatch, '
      + 'board_malformed, board_unavailable, '
      + 'board_publication_future_date, '
      + 'board_publication_out_of_order, b8_store_corrupt, '
      + 'board_record_failed',
      content: { 'application/json': { schema: {
        type: 'object', additionalProperties: false,
        required: ['ok', 'recorded', 'status', 'reason',
          'boardDate', 'mismatch'],
        properties: {
          ok: { const: false },
          recorded: { const: false },
          status: { type: ['string', 'null'], enum: [null, 'coded',
            'withheld', 'empty', 'unknown', 'identity_unbound',
            'identity_mismatch', 'malformed'] },
          reason: { type: 'string', enum: [
            'board_identity_code_forbidden',
            'board_identity_malformed', 'board_identity_mismatch',
            'board_malformed', 'board_unavailable',
            'board_publication_future_date',
            'board_publication_out_of_order', 'b8_store_corrupt',
            'board_record_failed'] },
          boardDate: { anyOf: [
            { type: 'string', format: 'date',
              pattern: '^\\d{4}-\\d{2}-\\d{2}$',
              minLength: 10, maxLength: 10 },
            { type: 'null' } ] },
          mismatch: { type: 'boolean' },
        } } } } },
  },
  };
}

export function buildOpenApi() {
  const paths = {};
  for (const r of PUBLIC_ROUTES) {
    paths[r.path] = paths[r.path] || {};
    paths[r.path][r.method.toLowerCase()] = {
      summary: r.summary,
      'x-auth': r.auth,
      ...(r.path === '/api/internal/board-identity'
        ? boardIdentityOperation()
        : { responses: {
          200: { description: 'OK' },
          ...(r.auth === 'user' ? { 401: { description: 'auth_required' } } : {}),
          422: { description: 'Refused with a plain reason' },
        } }),
    };
  }
  return {
    openapi: '3.1.0',
    info: {
      title: 'GOAT AI public app',
      version: '0.1.0',
      description: 'Subscriber app API. Entitlement comes from a signed provider webhook only. 18+ only.',
    },
    paths,
  };
}

// Route literals the server compares against, exact and prefix.
// The drift check uses these so a new server route cannot ship
// undocumented and a documented route cannot quietly vanish.
export function extractServerRoutes(source) {
  const exact = new Set();
  const prefixes = new Set();
  for (const m of String(source).matchAll(/path === '([^']+)'/g)) exact.add(m[1]);
  for (const m of String(source).matchAll(/path\.startsWith\('([^']+)'\)/g)) prefixes.add(m[1]);
  return { exact, prefixes };
}

export function openApiDrift(source) {
  const { exact, prefixes } = extractServerRoutes(source);
  const docPaths = new Set(PUBLIC_ROUTES.map((r) => r.path));
  const problems = [];
  for (const p of exact) {
    if (!docPaths.has(p)) problems.push(`server route ${p} missing from OpenAPI table`);
  }
  for (const r of PUBLIC_ROUTES) {
    const templated = r.path.replace(/\{[^}]+\}$/, '');
    const served = exact.has(r.path)
      || [...prefixes].some((pre) => r.path.startsWith(pre) || templated.startsWith(pre));
    if (!served) problems.push(`OpenAPI route ${r.method} ${r.path} not served by server.mjs`);
  }
  const seen = new Set();
  for (const r of PUBLIC_ROUTES) {
    const key = `${r.method} ${r.path}`;
    if (seen.has(key)) problems.push(`duplicate OpenAPI route ${key}`);
    seen.add(key);
  }
  return problems;
}
