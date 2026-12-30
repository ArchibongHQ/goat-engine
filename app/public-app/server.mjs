// Public application. The deployed entry is app/main.mjs, which loads
// subscriber records from Neon before creating this application.
// Running this file directly is local development only. Staging and
// production refuse to start here without injected Neon storage.
import { createServer } from 'node:http';
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { TIERS, getTierPolicy } from '../backend/chat-tiers/index.js';
import { CATEGORIES as CHALLENGE_CATEGORIES, PRIZE_MULTIPLIERS, createChallengeStore } from '../backend/challenge/index.js';
import { CATEGORIES as CODE_CATEGORIES, createCodeHub } from '../backend/code-hub/src/code-hub.js';
import { STREAK_LADDER, REDEEM_CATALOGUE, EARN_RULES, LoyaltyLedger } from '../backend/loyalty/src/loyalty.js';
import { createLocalDb, createLocalAuth, createLocalPayments, vendorStatus, LEGAL_VERSION, identityHash } from './local-services.mjs';
import { createVendorClients } from './vendors.mjs';
import { loadBoard, boardForTier, groundedChatPrompt } from './board-feed.mjs';
import { createDashboard, validateSettings } from './dashboard.mjs';
import { createNeonSettings } from './remote-settings.mjs';
import { createChatTelegram } from './chat-telegram.mjs';
import { createPayments } from '../payments/payments.mjs';
import { createFileStore } from '../payments/store.mjs';
import { flutterwaveSecondRail } from '../blocked-slice/index.mjs';
import { assertEnv, validateEnv } from '../liveproof-publicapp/liveproof.mjs';
import { createSessionAuthGuard } from '../liveproof-publicapp/session-auth.mjs';
import { createLocalBoardChat } from '../board-chat/src/local-entry.js';
import { SUPPORT_ARTICLES, SUPPORT_TAGS } from '../support/src/articles.mjs';
import { killSwitchPath, switchEngaged } from '../support/src/kill-switches.mjs';
import { announcementsPath, readAnnouncements, visibleAnnouncements } from '../support/src/announcements.mjs';
import {
  featureFlagPath, readFeatureFlags, isFlagEnabled, evaluateFlags,
} from '../support/src/feature-flags.mjs';
import { countryGate } from '../legal/policy.mjs';
import { createProduct, referralPage, cancelPage, liveScoresPage } from './product.mjs';
import { renderTemplate } from '../email/src/email.js';
import { createLiveScoreProvider } from './live-scores-provider.mjs';
import { createTicketTools } from './ticket-tools.mjs';
import { securityHeaders } from '../beta-ops/src/security-headers.mjs';
import { cspWithClerkHost, NEVER_LIST, ANNOUNCEMENTS, MANIFEST, ICON_SVG, SERVICE_WORKER, communityPage, neverPage } from './refill2.mjs';
import { onboardingPayload, createPushStore } from './first-run.mjs';
import { createLifecycleAlerts } from './lifecycle-alerts.mjs';
import { buildOpenApi } from './openapi.mjs';
import { createSubscriberLedger } from './subscriber-ledger.mjs';
import { clerkPageConfig } from './clerk-page.mjs';
import { clarityPublicConfig } from './clarity-tag.mjs';
import { normalizeShareCard, renderShareCardPng } from './share-card.mjs';
import { mergeSlips, splitSlip, viewSlip, compareOdds, parseSlipPhotoText, tipsterFanOut, marginTransparency, popularCodes } from './slip-tools.mjs';
import { bonusRealValue } from './bonus-tools.mjs';
import { bestPriceTable } from './best-price.mjs';
import { tiltCheck, bankrollGuardrail } from './guardrail-tools.mjs';
import { trustIndex, trustPage, responsiblePlayPage, termsPage, privacyPage, refundsPage } from './trust-pages.mjs';
import { loadPublicRecord, recordPage, findRunsDir } from './public-record.mjs';
import { assessPublicRecordFeed } from './public-record-feed.mjs';
import { loadScoredRecords } from './challenge-settlement.mjs';
import { createRateLimiter, policyFor } from './rate-limit.mjs';
import { createApiKeyStore, createIdempotencyStore, fingerprintBody,
  errorEnvelope, capabilitiesPayload, buildPublicApiOpenApi } from './public-api.mjs';
import { resolveBuildIdentity } from '../build-identity.mjs';

// Board-chat call site flag. Default off: the app is unchanged and no
// sequence is consumed. On ('1' or 'true'), the composing caller must
// inject boardChatDeps (signed envelope, keyring, providers); the
// local entry owns the persisted sequence store path from env, so
// restart replay, tier fencing and fail-closed store handling hold.
export const BOARD_CHAT_FLAG_ENV = 'GOAT_BOARD_CHAT_ENABLED';

export const PRICES = Object.freeze({
  'free-trial': [{ days: 1, naira: 0 }],
  jjc: [{ days: 1, naira: 200 }],
  'obong-owo': [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }],
  odogwu: [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }],
});

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');
const appJs = readFileSync(new URL('./app.js', import.meta.url), 'utf8');
const appCss = readFileSync(new URL('./app.css', import.meta.url), 'utf8');
// B35: RFC 9116 security contact. The file carries an honest
// placeholder on example.invalid until the domain is bought and a
// real mailbox exists; replace it before public deploy.
const securityTxt = readFileSync(new URL('./.well-known/security.txt', import.meta.url), 'utf8');

// Graceful stop for redeploy and rollback. Node is PID 1 in the
// image, and PID 1 only receives signals it has a handler for, so
// without this a Coolify stop hangs to the grace deadline and then
// hard-kills mid-request: a webhook grant can land with its answer
// lost, a checkout can die half written. First signal stops new
// work (503 draining, listener closed), lets in-flight requests
// finish, and exits 0. The 8s deadline force-closes stragglers;
// compose stop_grace_period 15s covers it with margin, and the
// config validator refuses a shorter grace. A second signal exits
// at once, for an operator who means it.
export function installGracefulShutdown(server, {
  timeoutMs = 8000,
  signals = process,
  exit = (code) => process.exit(code),
  log = (line) => console.log(line),
} = {}) {
  let closing = false;
  const onSignal = (signal) => {
    if (closing) {
      server.closeAllConnections?.();
      return exit(0);
    }
    closing = true;
    server.draining = true;
    log(`[shutdown] ${signal} received, draining in-flight requests`);
    const force = setTimeout(() => {
      log('[shutdown] drain deadline hit, force-closing connections');
      server.closeAllConnections?.();
      Promise.resolve(server.flushSubscriberStorage?.())
        .then(() => exit(0))
        .catch(() => {
          log('[shutdown] subscriber storage flush failed');
          exit(1);
        });
    }, timeoutMs);
    force.unref?.();
    // Idle keep-alive sockets must not hold the drain open, and a
    // socket that finishes mid-drain turns idle after the first
    // sweep, so sweep until the listener reports closed.
    const sweep = setInterval(() => server.closeIdleConnections?.(), 250);
    sweep.unref?.();
    server.close(() => {
      clearTimeout(force);
      clearInterval(sweep);
      Promise.resolve(server.flushSubscriberStorage?.())
        .then(() => {
          log('[shutdown] drained, exiting');
          exit(0);
        })
        .catch(() => {
          log('[shutdown] subscriber storage flush failed');
          exit(1);
        });
    });
    server.closeIdleConnections?.();
  };
  signals.on('SIGTERM', onSignal);
  signals.on('SIGINT', onSignal);
  return onSignal;
}

// Constant-time secret compare: hash both sides first so neither
// length nor prefix leaks through timing.
const secretMatches = (given, expected) => Boolean(expected)
  && timingSafeEqual(createHash('sha256').update(String(given || '')).digest(),
    createHash('sha256').update(String(expected)).digest());

// One tier source for /api/tiers and /pricing, so the page can never
// drift from the API prices.
const tiersPayload = () => Object.keys(TIERS).map((t) => ({ ...getTierPolicy(t), prices: PRICES[t] }));
const pricingPage = () => {
  const sections = tiersPayload().map((tier) => {
    const items = tier.prices.map((p) => `<li>NGN ${p.naira} for ${p.days} day${p.days === 1 ? '' : 's'}</li>`).join('');
    return `<section><h2>${tier.displayName}</h2><ul>${items}</ul></section>`;
  }).join('');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Pricing</title></head><body><h1>Pricing</h1><p>Prices in Nigerian naira, from the same tier data as /api/tiers.</p>${sections}</body></html>`;
};

export function createApp({ now = () => new Date(), dbPath = process.env.GOAT_LOCAL_DB || null, env = process.env, boardDir = undefined, fetchImpl = undefined, boardChatDeps = null, boardChatEnabled = undefined, database = undefined, rateLimits = undefined, runsDir = undefined, liveScoreProvider = undefined, serviceUserId = undefined, buildIdentityRoot = undefined, subscriberStorage = null } = {}) {
  // P0: production fails closed on missing or placeholder vendor env.
  assertEnv(env);
  const envMode = validateEnv(env).mode;
  const production = envMode === 'production';
  // Staging is public. Placeholder webhook secrets and the simulate
  // grant are localhost only, so both close in staging too.
  const deployed = production || envMode === 'staging';
  // Identity comes from the running artefact, never the caller.
  // buildIdentityRoot is a test seam only. A seam root reports a
  // seam-named source and can never bind, even if a caller sets it.
  const buildIdentity = resolveBuildIdentity({ env, ...(buildIdentityRoot ? { rootDir: buildIdentityRoot, seam: true } : {}) });
  const buildId = buildIdentity.buildId;
  // Clerk page wiring: publishable config for the browser, fail
  // closed until the key and authorized parties are both wired.
  // The CSP widens only in that configured state, to the exact
  // Clerk frontend API host.
  const clerkPage = clerkPageConfig(env);
  const clarityConfig = clarityPublicConfig(env);
  // The content security policy widens to the Clarity tag host only
  // in the configured state, exactly as it widens for Clerk. With no
  // project identifier, no Clarity address is allowed anywhere.
  const csp = clarityConfig.enabled
    ? cspWithClerkHost(clerkPage.frontendApi)
      .replace("script-src 'self'", "script-src 'self' https://www.clarity.ms")
      .replace("connect-src 'self'", "connect-src 'self' https://www.clarity.ms")
    : cspWithClerkHost(clerkPage.frontendApi);
  const loadCurrentBoard = () => loadBoard({
    ...(boardDir === undefined ? {} : { dir: boardDir }), env, now: now() });
  // Kill switches: shared file admin writes, read fresh per gated
  // request. Corrupt file stops every gated surface. Payment
  // webhooks stay open so a payment already taken still grants.
  const killPath = killSwitchPath(env)
    || (dbPath ? `${dbPath}.kill-switches.json` : null);
  const stopped = (name) => switchEngaged(killPath, name);
  const stoppedReply = (res, name) => json(res, 503,
    { ok: false, error: 'surface_stopped', switch: name });
  // Feature flags: own shared file admin writes, read fresh per
  // gated request. Corrupt file turns every flag off. A kill
  // switch beats a flag: incident stop answers surface_stopped,
  // planned rollout state answers feature_off.
  const flagPath = featureFlagPath(env)
    || (dbPath ? `${dbPath}.feature-flags.json` : null);
  const flagOffReply = (res, name) => json(res, 503,
    { ok: false, error: 'feature_off', flag: name });
  if (deployed && subscriberStorage?.mode !== 'neon') {
    throw new Error('subscriber_storage_neon_required_in_deployed_mode');
  }
  if (subscriberStorage?.mode === 'neon'
    && (dbPath || env.GOAT_LOCAL_DB || env.GOAT_PAYMENTS_STORE_PATH)) {
    throw new Error('subscriber_storage_local_path_forbidden_with_neon');
  }
  // Incident controls must reach this process in deployed mode.
  // Without a local database path there is no derived shared file,
  // so both paths are explicit operator configuration. Refusing
  // boot beats an admin toggle that silently stops nothing.
  if ((deployed || subscriberStorage?.mode === 'neon')
    && (!env.GOAT_KILL_SWITCH_PATH || !env.GOAT_ANNOUNCEMENTS_PATH)) {
    throw new Error('shared_control_paths_required_in_deployed_mode: set GOAT_KILL_SWITCH_PATH and GOAT_ANNOUNCEMENTS_PATH to the same shared files in public and admin');
  }
  // The composition root loads one subscriber snapshot before the app
  // starts. Mutations mark that snapshot dirty. The response gate
  // below waits for the storage transaction, so identity, trial,
  // referral, entitlement, payment, support, chat and audit writes do
  // not report success before Neon commits them. A failed commit
  // poisons this process on purpose: memory and Neon may differ, so
  // later writes must stop until a restart reloads the stored truth.
  let storageVersion = subscriberStorage?.version ?? null;
  let storageDirty = false;
  let storageError = null;
  let storageCommitPromise = null;
  let latestPaymentsState = subscriberStorage?.state?.paymentsState
    ? structuredClone(subscriberStorage.state.paymentsState) : null;
  let db;
  const flushStorage = async () => {
    if (!subscriberStorage) return;
    if (storageError) throw storageError;
    if (storageCommitPromise) {
      await storageCommitPromise;
      return flushStorage();
    }
    if (!storageDirty) return;
    storageCommitPromise = (async () => {
      while (storageDirty) {
        storageDirty = false;
        const result = await subscriberStorage.commit({
          localDb: structuredClone(db.data),
          paymentsState: latestPaymentsState
            ? structuredClone(latestPaymentsState) : null,
          expectedVersion: storageVersion,
        });
        storageVersion = result.version;
      }
    })().catch((error) => {
      storageError = error;
      throw error;
    }).finally(() => { storageCommitPromise = null; });
    return storageCommitPromise;
  };
  const scheduleStorageCommit = () => {
    if (!subscriberStorage) return;
    // Mark dirty only. The response gate and graceful shutdown own
    // the commit boundary, so a handler that saves and then awaits
    // outside work does not publish an intermediate state on a
    // microtask before the operation finishes.
    storageDirty = true;
  };
  db = createLocalDb({
    path: subscriberStorage ? null : dbPath,
    initialData: subscriberStorage?.state?.localDb || null,
    onSave: subscriberStorage ? scheduleStorageCommit : null,
    mode: subscriberStorage?.mode || null,
  });
  const auth = createLocalAuth({ db, now: () => now().getTime() });
  const payments = createLocalPayments({ db, prices: PRICES, now: () => now().getTime(),
    bachsEnabled: env.BACHS_STAGED_ENABLED === '1',
    webhookSecret: env.PAYSTACK_SECRET_KEY
      || (deployed ? null : env.GOAT_LOCAL_WEBHOOK_SECRET || 'local-placeholder-webhook-secret') });
  const bearer = (req) => (req.headers.authorization || '').replace(/^Bearer\s+/i, '') || null;
  // B39 join: Challenge entries live in the shared local store, so
  // they survive a restart and admin moderation decisions land here.
  // Each use reloads the collection first, the same join Code Hub
  // uses. Without a store path this stays in memory, as before.
  const challenge = () => {
    db.reloadCollection('challengeEntries');
    return createChallengeStore({ now,
      initial: db.data.challengeEntries || [],
      onChange: (entries) => { db.data.challengeEntries = entries; db.save(); } });
  };
  // Code Hub entries live in the shared local store, so they survive
  // a restart and admin moderation decisions land here. Each use
  // reloads the collection first, the same join the support queue
  // uses. Without a store path this stays in memory, as before.
  const codeHub = () => {
    db.reloadCollection('codeHubEntries');
    return createCodeHub({ now: () => now().getTime(),
      initial: db.data.codeHubEntries || [],
      onChange: (entries) => { db.data.codeHubEntries = entries; db.save(); } });
  };
  const loyalty = new LoyaltyLedger({ now: () => now().getTime() });
  // Database client injected from outside public-app; see vendors.mjs.
  const vendors = createVendorClients({ env, database, killSwitchPath: killPath, ...(fetchImpl ? { fetchImpl } : {}) });
  const supportWindowHours = Number(env.SUPPORT_RESPONSE_WINDOW_HOURS) > 0
    ? Number(env.SUPPORT_RESPONSE_WINDOW_HOURS) : null;
  const product = createProduct({ db, prices: PRICES, now: () => now().getTime(),
    supportWindowHours,
    // Billing is composed below. These callbacks run only after the
    // app has finished composing, when a referral reward must extend
    // the stronger active pass or check paid history across stores.
    externalEntitlementFor: (userId) => billing.entitlementFor(userId),
    extendExternalEntitlement: (input) => billing.extendPassDays(input),
    revokeExternalExtension: (input) => billing.revokeExtension(input),
    restoreExternalExtension: (input) => billing.restoreExtension(input),
    referralEmailSender: async ({ to, template, vars, idempotencyKey }) => {
      const rendered = renderTemplate(template, vars);
      return vendors.email.send({ to, ...rendered, idempotencyKey });
    },
    hasExternalPaidPassHistory: (userId) => billing.hasPaidPassHistory(userId),
    externalPaidPassEvidence: (userId) => billing.paidPassEvidence(userId),
    getBoard: loadCurrentBoard,
    tierPolicy: (tier) => { try { return getTierPolicy(tier); } catch { return null; } },
    // Decision 58: live scores by Gemini grounded search. Null when
    // no helper or key is configured, so tracking stays honestly
    // unavailable. Tests may inject a provider.
    liveScoreProvider: liveScoreProvider ?? createLiveScoreProvider({
      env, now: () => now().getTime(),
      ...(fetchImpl ? { fetchImpl } : {}) }) });
  // One board view builder for every surface. A paid tier sees the
  // full board. A Free Trial account sees the 3 odds slip code one
  // time only, through the account reveal record. An anonymous or
  // expired read sees no code at all.
  const boardViewFor = (tier, userId = null) => {
    const board = loadCurrentBoard();
    // Simple trial, Peter 26 Dec 2026: signup, next day 3 odds
    // code once on the signed-in dashboard, gone after 24 hours.
    // No board day recording or board identity secret gates the
    // trial code. Paid tiers see the full board as before.
    if (tier !== 'free-trial') return boardForTier(board, tier);
    if (!userId) return boardForTier(board, 'free-trial');
    const reveal = product.revealFreeTrialCode(userId, board);
    return boardForTier(board, 'free-trial',
      { freeTrialSlip: reveal.slip, freeTrialRevealState: reveal.state });
  };
  const neonSettings = createNeonSettings({ database: vendors.database,
    serviceUserId: serviceUserId ?? env.GOAT_SERVICE_USER_ID });
  const flagOn = (name, user) => {
    const state = readFeatureFlags(flagPath);
    const founding = user && state.flags[name]?.cohort === 'founding-first'
      ? product.isFounding(user.id) : false;
    return isFlagEnabled(state, name, { userId: user?.id, founding, now: now() });
  };
  const dashboard = createDashboard({ db, payments, now: () => now().getTime(), boardFor: (tier, userId) => boardViewFor(tier, userId), rawBoard: loadCurrentBoard, privacyStores: () => ({ loyalty, apiKeys, pushStore, billing }) });
  const chatTelegram = createChatTelegram({ db, payments, vendors, killSwitchPath: killPath, now: () => now().getTime(),
    promptFor: (tier, message) => groundedChatPrompt(boardForTier(loadCurrentBoard(), tier), message) });
  // Beta slice 2 billing: test mode or mock only, live keys fail
  // closed inside createPayments. Webhook secret is the provider
  // secret in test mode, the local placeholder otherwise.
  const billing = createPayments({
    now: () => now().getTime(), env,
    // Persistence seam: subscriber storage is the production path.
    // The file store remains only for labelled local development.
    store: subscriberStorage ? {
      load: () => (latestPaymentsState ? structuredClone(latestPaymentsState) : null),
      save: (state) => {
        latestPaymentsState = structuredClone(state);
        scheduleStorageCommit();
      },
    } : env.GOAT_PAYMENTS_STORE_PATH ? createFileStore(env.GOAT_PAYMENTS_STORE_PATH) : null,
    webhookSecret: env.PAYSTACK_SECRET_KEY
      || (deployed ? null : env.GOAT_LOCAL_WEBHOOK_SECRET || 'local-placeholder-webhook-secret'),
    bachsWebhookSecret: env.BACHS_WEBHOOK_SECRET
      || (deployed ? null : 'local-placeholder-webhook-secret'),
    confirmSecret: deployed ? null
      : env.GOAT_LOCAL_CONFIRM_SECRET || 'local-placeholder-confirm-secret',
    bachs: { enabled: env.BACHS_STAGED_ENABLED === '1', apiUrl: env.BACHS_API_URL },
    // Second naira rail: test key only, live key fails closed in
    // the adapter. Webhook hash checked inside handleWebhook.
    secondRail: flutterwaveSecondRail({ env }),
  });
  // One entitlement truth for every gate. Two checkout routes exist
  // (local payments and billing) with separate stores, so a signed
  // billing webhook used to grant a pass the board, dashboard and
  // chat gates never saw. Reads now take the stronger active pass
  // from either store; a refund or expiry in the granting store
  // removes it again. Holders of the payments object see this too,
  // because they call entitlementFor at request time.
  const localEntitlementFor = payments.entitlementFor.bind(payments);
  const TIER_RANK = { 'free-trial': 0, jjc: 1, 'obong-owo': 2, odogwu: 3 };
  payments.entitlementFor = (userId) => {
    // A freeze pauses the account, whichever store granted the pass.
    // The unified benefit record lives in the billing store; a legacy
    // local freeze record is honoured too, so neither shadow can
    // surface and serve tier or board while the clock is paused.
    if (billing.premiumBenefits.isFrozen(userId)
      || payments.premiumBenefits.isFrozen(userId)) return null;
    const unified = billing.premiumBenefits.entitlementFor(userId);
    // An adopted local Premium pass is authoritative in the billing
    // record. Its local shadow must never outrank or extend it again.
    if (unified) return unified; // Premium is top tier; grace included
    const local = localEntitlementFor(userId);
    const billed = billing.entitlementFor(userId);
    if (!local) return billed;
    if (!billed) return local;
    const rank = (e) => TIER_RANK[e.tier] ?? 0;
    if (rank(billed) !== rank(local)) return rank(billed) > rank(local) ? billed : local;
    return (billed.expiresAt || 0) > (local.expiresAt || 0) ? billed : local;
  };
  // Premium benefits have one authority: the benefit record in the
  // billing store, mutated atomically with the billing entitlement.
  // A billing Premium pass uses it directly. A local-only Premium
  // pass is adopted into that record once, after which the local
  // shadow grants nothing. Both stores holding Premium therefore
  // share one freeze allowance and one merch claim: no double dip.
  // A corrupt or unavailable billing store fails closed by name.
  const premiumBenefitSource = (userId, action = 'merch') => {
    try {
      billing.snapshot(userId);
      const legacy = (db.data.premiumBenefits || []).find((x) => x.userId === userId);
      if (legacy) {
        billing.premiumBenefits.migrateLegacy({
          userId, legacy, localEntitlement: (db.data.entitlements || []).find((e) => e.userId === userId) || null });
      }
      const state = billing.premiumBenefits.state(userId);
      if (state.entitlement) return { ok: true, entitlement: state.entitlement };
      if (billing.premiumBenefits.isFrozen(userId)
        || payments.premiumBenefits.isFrozen(userId)) {
        return { ok: true, entitlement: null, frozen: true };
      }
      const local = localEntitlementFor(userId);
      // Adoption is a migration step, not a side effect of a refused
      // freeze in grace: freeze adopts only an active local pass.
      if (local?.tier === 'odogwu'
        && (action === 'merch' || local.expiresAt > now().getTime())) {
        const adopted = billing.premiumBenefits.adoptLocalPremium(local);
        if (!adopted.ok) return { ok: false, reason: adopted.reason };
        return { ok: true, entitlement: adopted.entitlement };
      }
      return { ok: true, entitlement: payments.entitlementFor(userId) };
    } catch {
      return { ok: false, reason: 'premium_entitlement_source_unavailable' };
    }
  };
  // Referral reward trigger: a verified paid pass grant settles a
  // pending claim. Claim alone grants nothing, and a replayed paid
  // event returns entitlementGranted false, so it cannot grant the
  // referral days a second time.
  const withReferralSettlement = async (result, source) => {
    if (!result?.ok) return result;
    if (result.reference && result.action === 'payment.dispute_won') {
      if (!result.restored
        && !['paid', 'partially_refunded', 'pending'].includes(result.checkoutStatus)) {
        return { ...result, referral: { ok: true, status: 'none', giveDays: 0, getDays: 0, cash: 0 } };
      }
      let referral = product.restoreReferralForPaidReference(
        result.reference, { eventId: result.eventId,
          checkoutStatus: result.checkoutStatus });
      if (referral.status === 'none' && result.userId
        && ['paid', 'partially_refunded'].includes(result.checkoutStatus)) {
        const settled = product.settleReferralPaidPass(result.userId, {
          reference: result.reference, source: 'payment.dispute_won',
        });
        if (settled.status === 'rewarded') {
          referral = { ...settled, status: 'restored' };
          if ((result.cumulativeRefundMinor || 0) > 0 && result.amountMinor > 0) {
            product.revokeReferralForPaidReference(result.reference,
              'payment.partially_refunded', {
                refundMinor: result.cumulativeRefundMinor,
                amountMinor: result.amountMinor,
                cumulativeRefundMinor: result.cumulativeRefundMinor,
                eventId: result.eventId,
              });
          }
        }
      }
      const referralEmails = referral.status === 'restored'
        ? await product.flushReferralEmails({ limit: 2, userIds: referral.userIds || null })
        : null;
      return { ...result, referral, referralEmails };
    }
    if (result.entitlementGranted && result.entitlement?.userId) {
      const founding = product.assignFoundingForPaidPass(result.entitlement.userId);
      let referral = product.settleReferralPaidPass(result.entitlement.userId, {
        reference: result.entitlement.reference || result.reference || null, source,
      });
      if (result.reference
        && ['payment.partially_refunded', 'payment.refunded'].includes(result.action)) {
        const reversal = product.revokeReferralForPaidReference(
          result.reference, result.action, {
            refundMinor: result.refundMinor,
            amountMinor: result.amountMinor,
            cumulativeRefundMinor: result.cumulativeRefundMinor,
            eventId: result.eventId,
          });
        referral = { ...referral, reversal };
      }
      const referralEmails = referral.status === 'rewarded'
        ? await product.flushReferralEmails({ limit: 2, userIds: referral.userIds || null })
        : null;
      return { ...result, founding: founding ? product.foundingFor(result.entitlement.userId) : null,
        referral, referralEmails };
    }
    if (result.reference
      && ['payment.refunded', 'payment.partially_refunded', 'payment.disputed'].includes(result.action)) {
      const referral = product.revokeReferralForPaidReference(
        result.reference, result.action, {
          refundMinor: result.refundMinor,
          amountMinor: result.amountMinor,
          cumulativeRefundMinor: result.cumulativeRefundMinor,
          eventId: result.eventId,
        });
      return { ...result, referral };
    }
    return result;
  };
  // P0: write routes take identity from the verified session only.
  const ledger = createSubscriberLedger({ db, now: () => now().getTime() });
  // Announcements: the shared store admin writes, read fresh on each
  // request so a publish or expire lands on the next load. Missing
  // or empty store serves the frozen service-fact list; the first
  // real record replaces it whole. A corrupt store fails safe to
  // empty, never the frozen list and never a 500. Tier comes from
  // the live entitlement and founding from a pure read, never from
  // the request; an invalid token reads as guest.
  const annPath = announcementsPath(env)
    || (dbPath ? `${dbPath}.announcements.json` : null);
  const currentAnnouncements = (req) => {
    const store = readAnnouncements(annPath);
    if (store.corrupt) return [];
    if (!store.announcements.length) return ANNOUNCEMENTS;
    const user = auth.verify(bearer(req));
    return visibleAnnouncements(store.announcements, {
      nowMs: now().getTime(),
      founding: user ? product.isFounding(user.id) : false,
      tier: user ? payments.entitlementFor(user.id)?.tier ?? null : null,
    });
  };
  const ticketTools = createTicketTools({ boardFor: loadCurrentBoard });
  // Q84/Q86 first-run wiring: onboarding map and push shape.
  // In-memory until Neon
  // persistence lands at deploy; gated pieces say so.
  const pushStore = createPushStore({ env });
  // B53 lifecycle alerts (Q32 plus Q86 gate): expiry from server
  // state only, pass first then trial. Mock outbox, nothing sent.
  const lifecycleAlerts = createLifecycleAlerts({
    now: () => now().getTime(),
    expiryFor: (userId) => payments.entitlementFor(userId)?.expiresAt
      ?? product.trialStatus(userId).trial?.expiresAt ?? null,
    pushConfig: () => pushStore.config(),
  });
  const writeGuard = createSessionAuthGuard({ verifySession: (token) => auth.verify(token) });
  const guarded = async (req, path, body) => writeGuard.authorizeWrite({ method: req.method, path, headers: req.headers, body });
  // Board-chat composition, flag default off. Flag on with missing
  // deps, an invalid store path or a replayed bundle throws here, at
  // composition, before the server exists or any billing check runs.
  // Default billing reads the same entitlement store as /api/chat; an
  // injected billing in boardChatDeps overrides it.
  if (boardChatEnabled !== undefined && typeof boardChatEnabled !== 'boolean') {
    throw new Error('boardChatEnabled must be a boolean when provided, failing closed');
  }
  const boardChatOn = boardChatEnabled
    ?? ['1', 'true'].includes(String(env[BOARD_CHAT_FLAG_ENV] ?? '').trim().toLowerCase());
  let boardChat = null;
  if (boardChatOn) {
    if (!boardChatDeps?.envelope || !boardChatDeps?.keyring) {
      throw new Error('board-chat flag on but boardChatDeps envelope/keyring missing, failing closed');
    }
    // Deps supply envelope, keyring and providers, and may override
    // billing. Env and clock stay the composing app's own: a deps
    // object must not redirect the sequence store or the clock.
    boardChat = createLocalBoardChat({
      ...boardChatDeps,
      env,
      now: () => now().getTime(),
      billing: boardChatDeps.billing ?? {
        check: async ({ userId, tier }) => {
          const e = payments.entitlementFor(userId);
          return e && e.tier === tier ? { ok: true } : { ok: false, reason: 'unpaid' };
        },
      },
    });
  }

  // Tier delay is server stamped inside the chat agent on first
  // sight of the exact request. The call site passes no enqueue
  // time, so a body clock or a pre-warmed different message cannot
  // skip the JJC 60s or Obong Owo 10s delay.
  // Q47: auth and money routes reject unknown fields outright, so a
  // smuggled tier, role, amount or entitlement field can never be
  // silently carried into a handler that later trusts the body.
  const unknownFields = (body, allowed) =>
    Object.keys(body).filter((k) => !allowed.includes(k));
  const sendJson = (res, code, body) => {
    if (!res.headersSent) res.writeHead(code, { 'content-type': 'application/json' });
    res.end(JSON.stringify(body));
  };
  const json = (res, code, body) => {
    if (!subscriberStorage) return sendJson(res, code, body);
    flushStorage()
      .then(() => sendJson(res, code, body))
      .catch(() => sendJson(res, 503, {
        ok: false,
        error: 'subscriber_storage_unavailable',
        note: 'The write was not confirmed by subscriber storage. Retry after the service reloads stored state.',
      }));
    return res;
  };
  const readBody = (req) => new Promise((resolve) => {
    let data = '';
    let oversize = false;
    req.on('data', (c) => {
      if (oversize) return; // drain and discard, memory stays bounded
      data += c;
      if (data.length > 65536) { oversize = true; data = ''; }
    });
    req.on('end', () => {
      req.rawBody = data;
      if (oversize) return resolve(null);
      try { resolve(JSON.parse(data || '{}')); } catch { resolve(null); }
    });
    req.on('error', () => resolve(null));
  });

  // CP-39: rate limits per address, account and key on the
  // abuse-prone writes. Local memory counter until deploy swaps in
  // the edge or Upstash counter behind the same policies. Tests may
  // tighten a policy through rateLimits; a bad override fails
  // closed inside the limiter, never open.
  const rateLimiter = createRateLimiter({ now: () => now().getTime() });
  // CP-35: API keys hashed at rest, idempotent convert replays.
  // Local memory until durable storage lands at deploy.
  const apiKeys = createApiKeyStore({ now: () => now().getTime() });
  const apiIdempotency = createIdempotencyStore({ now: () => now().getTime() });

  const server = createServer(async (req, res) => {
    // Security headers on every response, from the one Q56 source of
    // truth in beta-ops. This app supplies only its CSP (Clerk host
    // widening lives in refill2) and HSTS only when deployed, where
    // TLS is terminated at the edge; sending it from a plain HTTP
    // localhost would pin a broken scheme in the browser.
    for (const [name, value] of Object.entries(securityHeaders({ csp, hsts: deployed }))) {
      res.setHeader(name.toLowerCase(), value);
    }
    if (subscriberStorage) {
      const originalEnd = res.end.bind(res);
      const originalWrite = res.write.bind(res);
      const originalWriteHead = res.writeHead.bind(res);
      let ending = false;
      let pendingHead = null;
      const pendingWrites = [];
      const releaseHead = () => {
        if (pendingHead && !res.headersSent) originalWriteHead(...pendingHead);
        pendingHead = null;
      };
      // Hold explicit headers until storage commits. Otherwise a
      // direct page route could send a success status before the
      // storage failure is known, and the status could not change.
      res.writeHead = (statusCode, statusMessage, headers) => {
        pendingHead = [statusCode, statusMessage, headers];
        res.statusCode = statusCode;
        return res;
      };
      // Hold streamed writes too, matching the admin gate: a route
      // that writes before ending must not send success bytes before
      // the storage commit is known to have landed.
      res.write = (...args) => {
        if (!storageDirty && !storageError && !storageCommitPromise) {
          releaseHead();
          return originalWrite(...args);
        }
        pendingWrites.push(args);
        flushStorage()
          .then(() => {
            releaseHead();
            for (const writeArgs of pendingWrites.splice(0)) originalWrite(...writeArgs);
          })
          .catch(() => {
            pendingWrites.length = 0;
            if (!ending) {
              ending = true;
              if (res.headersSent) originalEnd();
              else {
                originalWriteHead(503, { 'content-type': 'application/json' });
                originalEnd(JSON.stringify({
                  ok: false, error: 'subscriber_storage_unavailable',
                }));
              }
            }
          });
        return true;
      };
      res.end = (chunk, encoding, callback) => {
        if (ending) return originalEnd(chunk, encoding, callback);
        ending = true;
        flushStorage()
          .then(() => {
            releaseHead();
            for (const writeArgs of pendingWrites.splice(0)) originalWrite(...writeArgs);
            originalEnd(chunk, encoding, callback);
          })
          .catch(() => {
            if (!res.headersSent) {
              originalWriteHead(503, { 'content-type': 'application/json' });
            }
            originalEnd(JSON.stringify({
              ok: false, error: 'subscriber_storage_unavailable',
            }), callback);
          });
        return res;
      };
    }
    // Security headers on every response, from the one Q56 source of
    // truth in beta-ops. This app supplies only its CSP (Clerk host
    // widening lives in refill2) and HSTS only when deployed, where
    // TLS is terminated at the edge; sending it from a plain HTTP
    // localhost would pin a broken scheme in the browser.
    for (const [name, value] of Object.entries(securityHeaders({ csp, hsts: deployed }))) {
      res.setHeader(name.toLowerCase(), value);
    }
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    // CP-35: every v1 reply carries a request id the caller can
    // quote, in the header and in any error envelope.
    const requestId = path.startsWith('/api/v1/')
      ? `req_${randomBytes(8).toString('hex')}` : null;
    if (requestId) res.setHeader('x-request-id', requestId);
    const v1Error = (code, status, message) =>
      json(res, status, errorEnvelope(code, message, requestId));
    try {
      // Draining for a redeploy stop: no new work starts, health
      // included, so the edge stops routing here. Requests already
      // in flight passed this line before the signal and finish.
      if (server.draining) return json(res, 503, { error: 'draining' });
      // CP-39 gate, before any handler or body read. Identity is
      // the socket address (forwarded headers are not trusted), the
      // signed-in account when a session is presented, and the API
      // key when one is sent. All three are hashed before storage.
      const policy = policyFor(req.method, path);
      if (policy) {
        const identities = [`ip:${req.socket?.remoteAddress || 'unknown'}`];
        const token = bearer(req);
        if (token) {
          const user = auth.verify(token);
          if (user) identities.push(`account:${user.id}`);
        }
        if (req.headers['x-api-key']) identities.push(`key:${req.headers['x-api-key']}`);
        const verdict = rateLimiter.checkAll(policy.name, identities,
          rateLimits?.[policy.name] ?? policy);
        res.setHeader('ratelimit-limit', String(verdict.limit));
        res.setHeader('ratelimit-remaining', String(verdict.remaining));
        res.setHeader('ratelimit-reset', String(Math.ceil(verdict.resetAt / 1000)));
        if (!verdict.allowed) {
          res.setHeader('retry-after', String(verdict.retryAfterSec));
          if (requestId) return v1Error('rate_limited', 429,
            'Too many requests. Wait for the retry-after time, then try again.');
          return json(res, 429, { error: 'rate_limited',
            retryAfterSec: verdict.retryAfterSec,
            note: 'Too many requests. Wait a moment, then try again.' });
        }
      }
      if (path === '/api/analytics/clarity-config' && req.method === 'GET') {
        return json(res, 200, clarityConfig);
      }
      if (path === '/app.js' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/javascript; charset=utf-8' }); return res.end(appJs); }
      if (path === '/app.css' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/css; charset=utf-8' }); return res.end(appCss); }
      if (path === '/' || path === '/challenge' || path === '/code-hub' || path === '/rewards' || path === '/dashboard' || path === '/board') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(page);
      }
      // Refill2: PWA shell (Q86), community read-only (Promise 20),
      // never list (Q17), OpenAPI behind auth (Q109).
      if (path === '/.well-known/security.txt' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/plain; charset=utf-8' }); return res.end(securityTxt); }
      if (path === '/manifest.webmanifest' && req.method === 'GET') return json(res, 200, MANIFEST);
      if (path === '/icon.svg' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'image/svg+xml' }); return res.end(ICON_SVG); }
      if (path === '/service-worker.js' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/javascript; charset=utf-8', 'service-worker-allowed': '/' }); return res.end(SERVICE_WORKER); }
      if (path === '/community' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(communityPage(currentAnnouncements(req))); }
      if (path === '/never' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(neverPage()); }
      if (path === '/api/community/announcements') {
        if (req.method !== 'GET') return json(res, 405, { error: 'read_only', note: 'Announcements are read only. No posting here yet.' });
        return json(res, 200, { announcements: currentAnnouncements(req), readOnly: true });
      }
      if (path === '/api/never-list' && req.method === 'GET') return json(res, 200, NEVER_LIST);
      // Q109: OpenAPI contract for this app, behind auth, generated
      // from the full route table CI checks against this file.
      if (path === '/api/openapi.json' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, buildOpenApi());
      }

      // CP-35 public API. Catalogs are public, keys are minted by a
      // signed-in user, convert needs a key plus an idempotency
      // key. One error envelope, rate headers from the gate above.
      if (path.startsWith('/api/v1/')) {
        const apiPolicy = rateLimits?.api ?? policyFor('GET', path);
        if (path === '/api/v1/capabilities' && req.method === 'GET')
          return json(res, 200, { ...capabilitiesPayload(apiPolicy), requestId });
        if (path === '/api/v1/bookmakers' && req.method === 'GET')
          return json(res, 200, { ...product.bookmakerCoverage(), requestId });
        if (path === '/api/v1/openapi.json' && req.method === 'GET')
          return json(res, 200, buildPublicApiOpenApi());
        if (path === '/api/v1/keys') {
          const user = auth.verify(bearer(req));
          if (!user) return v1Error('auth_required', 401,
            'Sign in first. Keys are minted by a signed-in user and shown once.');
          if (req.method === 'GET')
            return json(res, 200, { keys: apiKeys.list(user.id), requestId });
          const body = await readBody(req);
          if (!body) return v1Error('invalid_json', 400, 'Send a JSON body.');
          if (req.method === 'POST') {
            const extra = unknownFields(body, ['label']);
            if (extra.length) return v1Error('unknown_fields', 422,
              `Unknown fields: ${extra.join(', ')}. Send only label.`);
            const minted = apiKeys.mint(user.id, body.label);
            if (!minted.ok) return v1Error(minted.reason, 422, minted.note);
            return json(res, 201, { ...minted, requestId });
          }
          if (req.method === 'DELETE') {
            if (!apiKeys.revoke(user.id, String(body.id || '')))
              return v1Error('api_key_not_found', 404, 'No live key with that id on your account.');
            return json(res, 200, { ok: true, revoked: true, requestId });
          }
          return v1Error('method_not_allowed', 405, 'Use GET, POST or DELETE on /api/v1/keys.');
        }
        if (path === '/api/v1/convert') {
          if (req.method !== 'POST')
            return v1Error('method_not_allowed', 405, 'Use POST on /api/v1/convert.');
          if (url.searchParams.has('api_key') || url.searchParams.has('apiKey')
              || url.searchParams.has('key'))
            return v1Error('api_key_in_url_refused', 422,
              'Send the key in the x-api-key header from your backend. URLs are logged, so a key there is refused.');
          const presented = req.headers['x-api-key'];
          if (!presented) return v1Error('api_key_required', 401,
            'Send your key in the x-api-key header. Mint one while signed in at POST /api/v1/keys.');
          const owner = apiKeys.verify(String(presented));
          if (!owner) return v1Error('api_key_invalid', 401,
            'That key is unknown or revoked. Mint a fresh key while signed in.');
          const idem = String(req.headers['idempotency-key'] || '').trim();
          if (!idem || idem.length > 128) return v1Error('idempotency_key_required', 422,
            'Send an idempotency-key header, up to 128 characters, so a retry never charges twice.');
          const body = await readBody(req);
          if (!body) return v1Error('invalid_json', 400, 'Send a JSON body.');
          const extra = unknownFields(body, ['legs', 'targetBookmakers']);
          if (extra.length) return v1Error('unknown_fields', 422,
            `Unknown fields: ${extra.join(', ')}. Send only legs and targetBookmakers.`);
          if (stopped('feature:conversion')) return stoppedReply(res, 'feature:conversion');
          if (!flagOn('conversion', { id: owner.userId })) return flagOffReply(res, 'conversion');
          const scope = `${owner.keyId}:${idem}`;
          const fingerprint = fingerprintBody(body);
          const prior = apiIdempotency.lookup(scope, fingerprint);
          if (prior.state === 'reused') return v1Error('idempotency_key_reused', 409,
            'That idempotency key already carried a different body. Use a fresh key for a new conversion.');
          if (prior.state === 'replay')
            return json(res, prior.status, { ...prior.body, requestId, idempotentReplay: true });
          const entitlement = payments.entitlementFor(owner.userId);
          const r = await product.convertFanOut(owner.userId,
            entitlement ? entitlement.tier : 'free-trial',
            { legs: body.legs, targetBookmakers: body.targetBookmakers,
              idempotencyKey: `v1:${scope}` });
          if (!r.ok) return v1Error(r.reason || 'conversion_refused',
            r.reason === 'tier_cannot_convert' ? 403 : 422,
            r.reason === 'tier_cannot_convert'
              ? 'Your current pass cannot convert through the API. A paid pass with conversion is required.'
              : 'The conversion was refused. Check the legs and target bookmakers, then retry with a fresh idempotency key.');
          const payload = { ...r, idempotentReplay: false };
          apiIdempotency.store(scope, fingerprint, 200, payload);
          return json(res, 200, { ...payload, requestId });
        }
        const known = ['/api/v1/capabilities', '/api/v1/bookmakers', '/api/v1/openapi.json'];
        if (known.includes(path))
          return v1Error('method_not_allowed', 405, `Use GET on ${path}.`);
        return v1Error('not_found', 404,
          'No such v1 route. See GET /api/v1/capabilities for the catalog.');
      }
      if (path === '/health') return json(res, storageError ? 503 : 200, {
        ok: !storageError,
        mode: subscriberStorage?.mode || 'local-development',
        storageLabel: subscriberStorage?.label || 'Local development only',
        storageVersion,
        envMode,
        money: false,
        subscriberData: subscriberStorage?.mode === 'neon',
        app: 'public',
        buildId,
        buildSource: buildIdentity.source,
        database: db.mode,
        counts: db.counts(),
      });
      // Q84: first ten minutes. Progress from server account state.
      if (path === '/api/flags' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        const state = readFeatureFlags(flagPath);
        const founding = user
          && Object.values(state.flags).some((f) => f.cohort === 'founding-first')
          ? product.isFounding(user.id) : false;
        return json(res, 200, { ok: true,
          flags: evaluateFlags(state, { userId: user?.id, founding, now: now() }) });
      }
      if (path === '/api/onboarding' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        return json(res, 200, onboardingPayload({ user, entitlement: user ? payments.entitlementFor(user.id) : null }));
      }
      // Q86 push shape: config names the gated state, subscribe
      // stores only endpoint plus public keys for a signed-in user.
      if (path === '/api/push/config' && req.method === 'GET') return json(res, 200, pushStore.config());
      if (path === '/api/push/subscribe' && (req.method === 'POST' || req.method === 'DELETE')) {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = req.method === 'POST'
          ? pushStore.subscribe(user.id, body.subscription)
          : pushStore.unsubscribe(user.id, body.endpoint);
        return json(res, r.ok ? 200 : 422, r);
      }
      // C-19 / PROD-043: Free Trial value is the 3 odds slip code,
      // one code one time, and nothing else. The conversion preview
      // was extra free value beside that rule, so its routes are
      // retired for every caller, trial or paid. Conversion itself
      // stays behind paid entitlement on the convert routes, and
      // the capped guest conversion stays its own public tool.
      if ((path === '/api/trial/preview/opt-in'
        || path === '/api/trial/preview/confirm'
        || path === '/api/trial/conversion-preview') && req.method === 'POST') {
        return json(res, 410, { ok: false, error: 'trial_preview_removed',
          note: 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. There is no trial preview. Paid plans convert codes for real.' });
      }
      // B53 lifecycle alerts: own consent, pending reminders and
      // mock outbox only. Identity from the session; expiry from
      // server state; unknown fields refused so no client can set
      // another account or a fake expiry.
      if (path === '/api/lifecycle-alerts' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, lifecycleAlerts.status(user.id));
      }
      if (path === '/api/lifecycle-alerts/consent' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['channel', 'consent', 'consentExpiresAt']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = lifecycleAlerts.consent(user.id, body);
        return json(res, r.status === 'scheduled' ? 200 : 422, r);
      }
      if (path === '/api/lifecycle-alerts/unsubscribe' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, []);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        return json(res, 200, lifecycleAlerts.unsubscribe(user.id));
      }
      // Q31: help articles published from the one support source.
      if (path === '/api/help' && req.method === 'GET')
        return json(res, 200, { articles: SUPPORT_ARTICLES, tags: SUPPORT_TAGS, reportProblem: '/api/support/report-problem' });
      // Q117: accumulator variance explainer, linked from long-odds slips.
      if (path === '/api/explainer/accumulator-variance' && req.method === 'GET')
        return json(res, 200, { title: 'Why long accumulators rarely land',
          body: 'Every added leg multiplies the odds and multiplies the chance of one leg spoiling the ticket. A 20-leg ticket at 1.20 per leg pays about 38 times, but each leg must land: at 80 percent per leg the whole ticket lands about 1 time in 87. Long odds feel close more often than they land. Stake only money you can afford to lose. 18+ only.',
          scope: 'The assistant answers GOAT football picks, slips and plan questions only. Off-topic requests get a refusal with a suggested question.' });
      // Q117: human page behind the long-odds slip link. Same words
      // as the API explainer, readable without JSON.
      if (path === '/explainer/accumulator-variance' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Why long accumulators rarely land</title></head><body><main><h1>Why long accumulators rarely land</h1><p>Every added leg multiplies the odds and multiplies the chance of one leg spoiling the ticket. A 20-leg ticket at 1.20 per leg pays about 38 times, but each leg must land: at 80 percent per leg the whole ticket lands about 1 time in 87. Long odds feel close more often than they land. Stake only money you can afford to lose. 18+ only.</p><p><a href="/#board">Back to the daily board</a></p></main></body></html>');
      }
      // Q31: signed-in users report a problem. Anonymous callers get 401.
      if (path === '/api/support/report-problem' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        if (!SUPPORT_TAGS.includes(body.tag)) return json(res, 422, { error: 'unknown_tag', tags: SUPPORT_TAGS });
        if (!String(body.summary ?? '').trim()) return json(res, 422, { error: 'summary_required' });
        const item = ledger.openSupportThread(user.id, { tag: body.tag,
          summary: String(body.summary).trim().slice(0, 500) });
        if (item.ok === false) return json(res, 429, item);
        return json(res, 201, { ok: true, item });
      }
      // CP-18: the support thread stays in the app under one
      // reference. Identity comes from the session only.
      if (path === '/api/support/threads' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, ledger.supportThreads(user.id));
      }
      if (path === '/api/support/threads/reply' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['reference', 'message']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = ledger.replySupportThread(user.id, body);
        return json(res, r.ok ? 201 : r.reason === 'thread_not_found' ? 404 : 422, r);
      }
      if (path === '/api/support/threads/satisfaction' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['reference', 'satisfied']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = ledger.satisfySupportThread(user.id, body);
        return json(res, r.ok ? 200 : r.reason === 'thread_not_found' ? 404 : 422, r);
      }
      if (path === '/api/vendors') return json(res, 200, { vendors: vendorStatus(env), validation: vendors.validation(), note: 'Names and codes only, never values. Partial or malformed vendor config fails closed; production never runs on a placeholder.' });
      // C-27 account recovery. Sign-in identity is Clerk, so the
      // first recovery path is Clerk itself: sign in again with the
      // same Google, Apple, Facebook, X, phone or username method,
      // or recover that account with its provider. A locked-out
      // subscriber who lost that method too gets a support intake
      // reference here. Intake grants nothing and proves nothing:
      // staff must verify identity against the Clerk contact on
      // file before any account change, never by persuasion in
      // chat. The reply is identical whether or not the contact
      // matches an account, and the contact is stored hashed only.
      if (path === '/api/auth/recovery' && req.method === 'GET') {
        return json(res, 200, { ok: true, provider: 'Clerk',
          steps: [
            'Sign in again with the same method you joined with: Google, Apple, Facebook, X, phone or username. Clerk keeps that identity, so a lost app session needs no reset here.',
            'If you lost that method, recover it with its provider first, for example your Google or Apple account recovery.',
            'If you cannot recover the method, send a recovery request and quote the reference. Support verifies identity against the Clerk contact on file before any change.',
          ],
          requestRoute: '/api/auth/recovery/request',
          note: 'Support never resets access from chat claims alone, and a recovery request never issues a session.' });
      }
      if (path === '/api/auth/recovery/request' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['contact', 'note']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const contact = typeof body.contact === 'string' ? body.contact.trim() : '';
        if (contact.length < 3 || contact.length > 120) {
          return json(res, 422, { error: 'contact_required',
            note: 'Send the email or phone number on your Clerk account.' });
        }
        db.data.recoveryRequests = (db.data.recoveryRequests || [])
          .filter((r) => now().getTime() - r.createdAtMs < 30 * 24 * 3600e3)
          .slice(-999);
        const reference = `REC-${randomBytes(3).toString('hex').toUpperCase()}`;
        db.data.recoveryRequests.push({ reference,
          contactHash: identityHash('recovery-contact', contact),
          note: typeof body.note === 'string' ? body.note.trim().slice(0, 500) : '',
          status: 'pending-identity-proof',
          createdAtMs: now().getTime() });
        db.audit('auth.recovery_requested', { reference }, now().getTime());
        db.save();
        return json(res, 202, { ok: true, reference,
          note: 'Recovery request received. If the contact matches an account, support verifies identity against the Clerk contact on file and answers through that contact. Quote your reference. This request alone changes nothing and issues no session.' });
      }
      if (path === '/api/auth/register' && req.method === 'POST') {
        if (deployed) return json(res, 403, { error: 'social_login_required', note: 'Password sign-in is off. Sign in through Clerk with Google, Apple, Facebook, X, phone or username. No KYC at all.' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['email', 'password', 'ageDeclared18', 'legalVersion']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = auth.register(body); if (r.ok) { try { await vendors.email.send({ to: r.user.email, subject: 'Welcome to GOAT AI', text: 'Your local beta account is ready.' }); } catch (e) { await vendors.errors.capture(e, { route: 'register-welcome-email' }); } } return json(res, r.ok ? 201 : 422, r);
      }
      if (path === '/api/auth/login' && req.method === 'POST') {
        if (deployed) return json(res, 403, { error: 'social_login_required', note: 'Password sign-in is off. Sign in through Clerk with Google, Apple, Facebook, X, phone or username. No KYC at all.' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['email', 'password']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = auth.login(body); return json(res, r.ok ? 200 : r.reason === 'login_locked' ? 423 : 401, r);
      }
      // Clerk session route: the web app sends the Clerk session JWT
      // as Bearer after Google, Apple, Facebook, X, phone or username
      // sign-in. Password and email code sign-in stay off. The JWT is
      // verified against Clerk JWKS (vendors.auth.clerkVerifyJwt),
      // first sight provisions the app user plus the Free Trial
      // (next day 3 odds code once, visible 24 hours, no chat), and the reply carries
      // token every other route already accepts. Paid entitlement is
      // never granted here, whatever tier the claim carries.
      if (path === '/api/auth/clerk-config' && req.method === 'GET')
        return json(res, 200, { ...clerkPage, legalVersion: LEGAL_VERSION });
      if (path === '/api/auth/clerk-session' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['ageDeclared18', 'legalVersion']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const token = bearer(req);
        if (!token) return json(res, 401, { ok: false, error: 'clerk_session_rejected', reason: 'missing_token' });
        const verified = await vendors.auth.clerkVerifyJwt(token);
        if (!verified.ok) return json(res,
          verified.reason === 'clerk_not_configured' ? 503 : 401,
          { ok: false, error: 'clerk_session_rejected', reason: verified.reason });
        // Second factor state comes only from the verified token,
        // as a separate argument the client body cannot reach.
        const r = auth.provisionClerk(verified.principal, body,
          { mfaVerified: verified.mfaVerified, mfaAgeMin: verified.mfaAgeMin });
        if (!r.ok) return json(res, 422, r);
        // Free Trial starts once, on first Clerk sign-in. A returning
        // user gets trial_already_used and keeps the original window.
        // A deleted identity that rejoins starts no second trial.
        if (!r.trialAlreadyUsed) product.startTrial(r.user.id);
        return json(res, r.provisioned ? 201 : 200, { ...r,
          entitlement: payments.entitlementFor(r.user.id),
          trial: product.trialStatus(r.user.id).trial,
          note: 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. No chat. Paid tiers come from checkout and the signed payment webhook only.' });
      }
      if (path === '/api/auth/logout' && req.method === 'POST') return json(res, 200, auth.logout(bearer(req)));
      if (path === '/api/auth/legal-accept' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = auth.acceptLegal(user.id, body.legalVersion);
        return json(res, r.ok ? 200 : 422, r);
      }
      // SEC-014: the legacy redeem route bound a caller-supplied
      // Telegram identifier with no proof the caller controlled that
      // Telegram account, so anyone could bind a victim identifier
      // to their own account. Both legacy routes are retired. The
      // one link flow is POST /api/telegram/link-start, then the
      // code is sent from inside Telegram to the bot, which proves
      // control of the Telegram side before anything binds.
      if ((path === '/api/auth/telegram/link-token'
        || path === '/api/auth/telegram/redeem') && req.method === 'POST') {
        return json(res, 410, { ok: false, error: 'telegram_link_flow_moved',
          note: 'Start linking while signed in at POST /api/telegram/link-start, then send the code to the bot from your own Telegram account. A Telegram identifier sent in a request body is never bound.' });
      }
      if (path === '/api/auth/telegram/unlink' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const r = auth.unlinkTelegram(user.id);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/internal/board-identity' && req.method === 'POST') {
        // Lane841 producer identity entry. Server-to-server only:
        // generation completion posts identity only, hashes and leg
        // tuples, never the code or the whole board, after the
        // bundle is signed and before the serving pointer flips.
        // Secret from the vault through env at deploy; deployed
        // mode has no placeholder, so an unset secret refuses
        // every call. The app loads its own signed board and
        // validates the identity against it; the payload alone is
        // never trusted. Failure blocks only the paid board
        // identity path through the publish result; the board
        // stays readable, paid tiers are unaffected, and the
        // simple trial code is never gated here. Downside: a new
        // authenticated surface and app store availability coupled
        // to generation, named in the lane packet.
        const expected = env.GOAT_BOARD_IDENTITY_SECRET
          || (deployed ? null : 'local-placeholder-board-identity-secret');
        if (!secretMatches(req.headers['x-board-identity-secret'],
          expected)) {
          return json(res, 401,
            { ok: false, error: 'board_identity_auth_required' });
        }
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        // Lane855: no board argument. The seam loads through
        // getBoard inside its own guard, so a throwing board
        // loader refuses named board_malformed 422 here instead
        // of escaping as a generic 500 before the guard runs.
        const published = product.publishBoardIdentity(body);
        return json(res, published.ok ? 200 : 422, published);
      }
      if (path === '/api/telegram/parity' && req.method === 'GET') {
        // Bot server-to-server only. Secret from env at deploy; the
        // local placeholder secret never works in production.
        const expected = env.GOAT_TELEGRAM_PARITY_SECRET || (deployed ? null : 'local-placeholder-parity-secret');
        if (!secretMatches(req.headers['x-telegram-parity-secret'], expected)) return json(res, 401, { error: 'parity_auth_required' });
        if (!flagOn('telegram-parity', null)) return flagOffReply(res, 'telegram-parity');
        const linked = auth.userByTelegramId(url.searchParams.get('telegramId') || '');
        if (!linked) return json(res, 404, { error: 'telegram_not_linked' });
        const d = dashboard.get(linked.id);
        return json(res, 200, { userId: linked.id, profile: d.profile, subscription: d.subscription,
          reports: { status: d.reports.status, date: d.reports.date, access: d.reports.access, counts: d.reports.counts },
          slips: d.slips, feelingLucky: d.feelingLucky, history: d.history });
      }
      if (path === '/api/auth/me') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { user, entitlement: payments.entitlementFor(user.id), trial: product.trialStatus(user.id).trial, founding: product.foundingFor(user.id), referral: product.referral(user.id) });
      }
      if (path === '/api/payments/checkout' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (stopped('feature:payments')) return stoppedReply(res, 'feature:payments');
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        if (!user.legalAccepted) return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
        // Worldwide except blocked list. Country is optional for API
        // callers; when supplied it must pass the gate. The web page
        // always sends it.
        if (body.country !== undefined && !countryGate({ country: body.country }).allowed)
          return json(res, 422, { error: 'country_blocked', reason: countryGate({ country: body.country }).reason });
        const extra = unknownFields(body, ['tier', 'days', 'provider', 'country']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        if (!flagOn('payments', user)) return flagOffReply(res, 'payments');
        const r = payments.startCheckout({ userId: user.id, tier: body.tier, days: body.days, provider: body.provider });
        if (r.ok && env.PAYSTACK_HELPER_PATH && (body.provider || 'paystack') === 'paystack') {
          const init = await vendors.payments.paystackInitialize({ email: user.email, amountMinor: r.checkout.amountMinor, reference: r.checkout.reference });
          if (!init.ok) return json(res, 502, { ok: false, error: 'paystack_init_failed', detail: init.error || null, checkout: r.checkout });
          return json(res, 201, { ...r, hostedCheckoutUrl: init.authorizationUrl, mode: 'paystack-test', note: 'Paystack test hosted checkout. Entitlement from verified webhook only.' });
        }
        return json(res, r.ok ? 201 : 422, r);
      }
      if (path === '/api/payments/webhook' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        if (env.PAYSTACK_HELPER_PATH && ['charge.success', 'refund.processed', 'refund.success', 'charge.dispute.create'].includes(body.event)) {
          const reference = body.data?.reference;
          // Fence before any outbound provider call: a forged call
          // with an invented reference must not spend provider
          // quota. The provider signature header must be present
          // and the reference must name a checkout this server
          // created; entitlement still comes only from the
          // provider verify result matching amount and currency.
          if (!req.headers['x-paystack-signature']
            || !payments.checkoutState(reference)) {
            return json(res, 422, { ok: false, reason: 'unknown_reference',
              entitlementGranted: false });
          }
          const verified = await vendors.payments.paystackVerify(reference);
          const r = await withReferralSettlement(payments.grantVerifiedPaystack({ reference, amountMinor: verified.amountMinor, currency: verified.currency, status: verified.status, paidAt: verified.paidAt }), 'paystack_webhook_verified');
          return json(res, r.ok ? 200 : 422, r);
        }
        const r = await withReferralSettlement(payments.handleWebhook(req.rawBody, req.headers['x-local-signature']), 'webhook');
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/payments/simulate-success' && req.method === 'POST') {
        // Phase out placeholders: simulate-success never exists in
        // staging or production, nor once a real Paystack test key
        // is wired. Then entitlement comes from the signed webhook.
        if (deployed || env.PAYSTACK_SECRET_KEY || env.PAYSTACK_HELPER_PATH) return json(res, 404, { error: 'not_found' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = await withReferralSettlement(payments.simulateProviderSuccess(body.reference), 'webhook');
        return json(res, r.ok ? 200 : 422, { ...r, note: 'Local placeholder only: stands in for the provider webhook. No money moved.' });
      }
      if (path === '/api/payments/verify-reference' && req.method === 'POST') {
        // Localhost cannot receive Paystack webhooks. After hosted
        // checkout return, provider verify API is the proof; client
        // claim alone grants nothing.
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (!env.PAYSTACK_HELPER_PATH) return json(res, 404, { error: 'not_found' });
        const body = await readBody(req); if (!body?.reference) return json(res, 400, { error: 'reference_required' });
        const verified = await vendors.payments.paystackVerify(body.reference);
        const r = await withReferralSettlement(payments.grantVerifiedPaystack({ reference: body.reference, amountMinor: verified.amountMinor, currency: verified.currency, status: verified.status, paidAt: verified.paidAt }), 'paystack_webhook_verified');
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/payments/entitlement') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { entitlement: payments.entitlementFor(user.id) });
      }
      // Premium freeze and merch claim. Identity and tier come from
      // the verified session and its entitlement source only. A body
      // userId, tier, role or entitlement field is an unknown field
      // and refuses before any benefit record can move.
      if ((path === '/api/premium/freeze' || path === '/api/premium/merch/claim')
        && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (!user.legalAccepted) return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
        const body = await readBody(req);
        if (!body || typeof body !== 'object' || Array.isArray(body)) {
          return json(res, 400, { error: 'invalid_json' });
        }
        const allowed = path === '/api/premium/freeze' ? ['days'] : ['size'];
        const extra = unknownFields(body, allowed);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        if (path === '/api/premium/freeze'
          && (!Number.isInteger(body.days) || body.days < 1 || body.days > 366)) {
          return json(res, 422, { ok: false, reason: 'freeze_days_invalid' });
        }
        if (path === '/api/premium/merch/claim' && body.size !== undefined
          && body.size !== null
          && (typeof body.size !== 'string' || !body.size.trim() || body.size.length > 16)) { // rule-map: D34 effect=cap
          return json(res, 422, { ok: false, reason: 'merch_size_invalid' });
        }
        // Decide refusals that need no migration first, so a refused
        // request never adopts, migrates or writes audit.
        const legacyRow = (db.data.premiumBenefits || []).find((x) => x.userId === user.id);
        const billingRecord = billing.premiumBenefits.recordFor(user.id);
        const mergedNow = payments.entitlementFor(user.id);
        const localNow = (db.data.entitlements || []).find((e) => e.userId === user.id);
        const legacyEventEnd = Math.max(legacyRow?.frozenUntil || 0,
          legacyRow?.merch?.claimedAt || 0);
        const legacyPeriodEnd = legacyEventEnd
          ? legacyEventEnd + 62 * 24 * 3600e3 : null;
        const billingNow = billing.entitlementFor(user.id);
        const epochStale = (billingRecord?.benefitPeriodEndsAtMs
          && localNow?.grantedAt > billingRecord.benefitPeriodEndsAtMs + 2 * 24 * 3600e3)
          || (legacyPeriodEnd && billingNow?.grantedAt
            > legacyPeriodEnd + 2 * 24 * 3600e3)
          || (legacyPeriodEnd && localNow?.tier === 'odogwu'
            && legacyRow?.entitlementReference !== localNow.reference
            && localNow.grantedAt > legacyPeriodEnd + 2 * 24 * 3600e3);
        if (path === '/api/premium/freeze'
          && (billing.premiumBenefits.isFrozen(user.id)
            || payments.premiumBenefits.isFrozen(user.id))) {
          return json(res, 409, { ok: false, reason: 'already_frozen' });
        }
        if (!mergedNow && localNow?.tier === 'odogwu'
          && localNow.expiresAt + 2 * 24 * 3600e3 <= now().getTime()) {
          return json(res, 403, { ok: false, reason: path === '/api/premium/freeze'
            ? 'freeze_requires_active_entitlement' : 'merch_premium_only' });
        }
        if (!mergedNow && !(localNow?.tier === 'odogwu')) {
          return json(res, 403, { ok: false, reason: path === '/api/premium/freeze'
            ? 'freeze_requires_active_entitlement' : 'merch_premium_only' });
        }
        if (path === '/api/premium/freeze' && mergedNow?.tier === 'odogwu'
          && mergedNow.expiresAt <= now().getTime()) {
          return json(res, 403, { ok: false, reason: 'freeze_requires_active_entitlement' });
        }
        if (path === '/api/premium/freeze') {
          const used = epochStale ? 0 : Math.min(30, (billingRecord?.freezeDaysUsed || 0)
            + (billingRecord?.legacyMigrated ? 0 : (legacyRow?.freezeDaysUsed || 0)));
          if (body.days > 30 || used + body.days > 30) {
            return json(res, 422, { ok: false,
              reason: 'freeze_not_in_tier_or_over_max', maxDays: 30, freezeDaysUsed: used }); // rule-map: D34 effect=cap
          }
        } else if (billing.premiumBenefits.isFrozen(user.id)
          || payments.premiumBenefits.isFrozen(user.id)) {
          return json(res, 403, { ok: false, reason: 'merch_premium_only' });
        } else if (!epochStale && (billingRecord?.merch || legacyRow?.merch)) {
          const frozen = billing.premiumBenefits.isFrozen(user.id)
            || payments.premiumBenefits.isFrozen(user.id);
          if (!frozen) return json(res, 409, { ok: false,
            reason: 'merch_already_claimed',
            merch: billingRecord?.merch || legacyRow.merch });
        }
        if (legacyRow && (!Number.isInteger(legacyRow.freezeDaysUsed)
          || legacyRow.freezeDaysUsed < 0 || legacyRow.freezeDaysUsed > 30)) {
          return json(res, 409, { ok: false, reason: 'premium_entitlement_source_unavailable' });
        }
        if (localNow?.tier === 'odogwu' && !billing.premiumBenefits.state(user.id).entitlement
          && (typeof localNow.reference !== 'string' || !localNow.reference
            || localNow.reference.length > 128
            || !Number.isFinite(localNow.grantedAt) || !Number.isFinite(localNow.expiresAt)
            || localNow.expiresAt <= localNow.grantedAt
            || localNow.expiresAt - localNow.grantedAt > 62 * 24 * 3600e3
            || localNow.grantedAt > now().getTime() + 24 * 3600e3)) {
          return json(res, 409, { ok: false, reason: 'premium_entitlement_source_unavailable' });
        }
        const source = premiumBenefitSource(user.id, path === '/api/premium/freeze' ? 'freeze' : 'merch');
        if (!source.ok) return json(res, 409, { ok: false, reason: source.reason });
        if (source.entitlement && source.entitlement.tier !== 'odogwu') {
          return json(res, 403, { ok: false,
            reason: path === '/api/premium/freeze'
              ? 'freeze_not_in_tier_or_over_max' : 'merch_premium_only' });
        }
        const result = path === '/api/premium/freeze'
          ? billing.premiumBenefits.freeze({ userId: user.id, days: body.days,
              shadowExpiresAt: (() => { const l = (db.data.entitlements || [])
                  .find((e) => e.userId === user.id && e.tier === 'odogwu');
                return l && typeof l.reference === 'string' && l.reference.length <= 128 // rule-map: D34 effect=cap
                  && Number.isFinite(l.grantedAt) && Number.isFinite(l.expiresAt)
                  && l.expiresAt > l.grantedAt && l.expiresAt - l.grantedAt <= 62 * 24 * 3600e3
                  && l.grantedAt <= now().getTime() + 24 * 3600e3 ? l.expiresAt : null; })() })
          : billing.premiumBenefits.claimMerch({ userId: user.id, size: body.size ?? null });
        if (result.ok) {
          db.data.premiumBenefits = (db.data.premiumBenefits || []).filter((x) => x.userId !== user.id); // rule-map: D34 effect=filter
          db.save();
          return json(res, path === '/api/premium/freeze' ? 200 : 201, result);
        }
        const status = ['already_frozen', 'merch_already_claimed'].includes(result.reason)
          ? 409
          : ['freeze_requires_active_entitlement', 'merch_premium_only'].includes(result.reason)
            ? 403 : 422;
        return json(res, status, result);
      }
      // Merch fulfilment is an admin operation. The admin role comes
      // only from the verified session record, which Clerk provisioning
      // sets from a server-side claim after its second-factor gate.
      // A role, tier or admin flag in the body grants nothing.
      if (path === '/api/admin/premium/merch/fulfil' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (!Array.isArray(user.roles) || !user.roles.includes('admin')) {
          return json(res, 403, { error: 'admin_required' });
        }
        const body = await readBody(req);
        if (!body || typeof body !== 'object' || Array.isArray(body)) {
          return json(res, 400, { error: 'invalid_json' });
        }
        const extra = unknownFields(body, ['userId', 'trackingRef']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        if (typeof body.userId !== 'string' || !body.userId
          || typeof body.trackingRef !== 'string' || !body.trackingRef.trim()
          || body.trackingRef.length > 128) {
          return json(res, 422, { ok: false, reason: 'merch_fulfilment_fields_invalid' });
        }
        const legacy = (db.data.premiumBenefits || []).find((x) => x.userId === body.userId);
        const existingMerch = billing.premiumBenefits.recordFor(body.userId)?.merch || legacy?.merch;
        if (!existingMerch || !['pending_fulfilment', 'fulfilled'].includes(existingMerch.status)) {
          return json(res, 404, { ok: false, reason: 'merch_not_claimed' });
        }
        if (existingMerch.status === 'fulfilled') {
          return json(res, 409, { ok: false, reason: 'merch_already_fulfilled', merch: existingMerch });
        }
        if (legacy) {
          billing.premiumBenefits.migrateLegacy({
            userId: body.userId, legacy,
            localEntitlement: (db.data.entitlements || []).find((e) => e.userId === body.userId) || null });
        }
        const result = billing.premiumBenefits.fulfilMerch({
          userId: body.userId, trackingRef: body.trackingRef,
          actorUserId: user.id });
        if (result.ok) {
          db.data.premiumBenefits = (db.data.premiumBenefits || []).filter((x) => x.userId !== body.userId); // rule-map: D34 effect=filter
          db.save();
          return json(res, 200, result);
        }
        const status = result.reason === 'merch_not_claimed' ? 404
          : result.reason === 'merch_already_fulfilled' ? 409 : 422;
        return json(res, status, result);
      }
      if (path === '/api/board' || path === '/api/board/slips' || path === '/api/board/fixtures') {
        const user = auth.verify(bearer(req));
        const entitlement = user ? payments.entitlementFor(user.id) : null;
        // Peter's correction of 20 Dec 2026: the Free Trial value is
        // the 3 odds slip code shown one time only. An active trial
        // never sees the full board. Anonymous and expired reads see
        // no code.
        const board = boardViewFor(entitlement ? entitlement.tier : 'free-trial',
          !entitlement || entitlement.tier === 'free-trial'
            ? user?.id || null : null);
        if (!entitlement && user) board.trial = product.trialStatus(user.id).trial;
        if (path === '/api/board/slips') return json(res, 200, { status: board.status, date: board.date, access: board.access, slips: board.slips });
        if (path === '/api/board/fixtures') return json(res, 200, { status: board.status, date: board.date, access: board.access, counts: board.counts, fixtures: board.fixtures });
        return json(res, 200, board);
      }
      if (path === '/pricing') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(pricingPage());
      }
      if (path === '/api/tiers') {
        return json(res, 200, { tiers: tiersPayload() });
      }
      if (path === '/api/chat' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const user = auth.verify(bearer(req));
        // Unknown claimed tier fails closed with no detail echoed
        // (main-side guard); an entitled caller ignores body tier.
        const entitlement = user ? payments.entitlementFor(user.id) : null;
        if (!entitlement && body.tier !== undefined && !Object.hasOwn(TIERS, body.tier)) {
          return json(res, 400, { error: 'invalid_tier' });
        }
        if (!user) return json(res, 401, { error: 'auth_required', note: 'Sign in first. Billing is checked before any AI call; tier comes from your entitlement, never from the request.' });
        if (!user.legalAccepted) return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION, note: 'Beta chats are logged. Accept the draft Terms first.' });
        if (!stopped('feature:llm-chat') && !flagOn('llm-chat', user)) return flagOffReply(res, 'llm-chat');
        const r = await chatTelegram.submitChat({ userId: user.id, message: body.message || '', action: body.action || 'chat', channel: 'web' });
        if (r.reason === 'surface_stopped') {
          return json(res, 503, { ...r, error: 'surface_stopped', switch: 'feature:llm-chat' });
        }
        return json(res, r.ok ? 200 : 422, { ...r, note: 'Billing and quota checked before AI; tier delay queues the answer. aiMode is vendor for a real model reply, vendor-error with aiStatus and aiError when the vendor call failed, local-placeholder when no model is configured.' });
      }
      if (path === '/api/chat/status' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const r = await chatTelegram.jobStatus(user.id, url.searchParams.get('id') || '');
        return json(res, r.ok ? 200 : 404, r);
      }
      if (path === '/api/chat/history' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { history: chatTelegram.history(user.id) });
      }
      if (path === '/api/telegram/link-start' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const r = chatTelegram.linkStart(user.id);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/telegram/unlink' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, chatTelegram.unlink(user.id));
      }
      if (path === '/api/telegram' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { telegram: chatTelegram.telegramStatus(user.id) });
      }
      if (path === '/api/telegram/webhook' && req.method === 'POST') {
        // Q67 local webhook: secret header, dedupe, kill switch that
        // spares the web. Live needs a public URL and the secret set
        // through Secure Vault; locally a test secret is used.
        if (env.GOAT_TELEGRAM_BOT_DISABLED === '1') return json(res, 503, { error: 'bot_disabled', note: 'Bot kill switch is on. The web app is unaffected.' });
        // Canonical name first: DEPLOY.md requires
        // TELEGRAM_WEBHOOK_SECRET, the GOAT_ spelling is the alias.
        const expected = env.TELEGRAM_WEBHOOK_SECRET || env.GOAT_TELEGRAM_WEBHOOK_SECRET
          || (deployed ? null : 'local-placeholder-webhook-secret');
        if (!secretMatches(req.headers['x-telegram-bot-api-secret-token'], expected)) return json(res, 401, { error: 'bad_webhook_secret' });
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = await chatTelegram.handleWebhookUpdate(body);
        return json(res, r.status, r);
      }
      if (path === '/api/board-chat' && req.method === 'POST' && boardChat) {
        const body = await readBody(req);
        if (!body || typeof body !== 'object' || Array.isArray(body)
          || typeof body.message !== 'string'
          || (body.slip !== undefined && !Array.isArray(body.slip))) {
          return json(res, 400, { error: 'invalid_json' });
        }
        // Tier and identity come from the verified session and its
        // entitlement only, never the request body. No session means
        // Free Trial fencing, so no codes can leak.
        const user = auth.verify(bearer(req));
        if (stopped('feature:llm-chat')) return stoppedReply(res, 'feature:llm-chat');
        if (!flagOn('llm-chat', user)) return flagOffReply(res, 'llm-chat');
        const entitlement = user ? payments.entitlementFor(user.id) : null;
        const userId = user ? user.id : 'anonymous';
        const tier = entitlement ? entitlement.tier : 'free-trial';
        try {
          const result = await boardChat.handle({
            userId,
            tier,
            message: body.message,
            slip: body.slip,
          });
          return json(res, 200, result);
        } catch {
          // Generic error only: detail could carry board content a
          // tier may not see.
          return json(res, 500, { error: 'server_error' });
        }
      }
      // Ticket verbs (promises 1, 2, 3, 6, 9, 10), Q38 lookup, Q43
      // bundle honesty. Paid entitlement only, identity and tier from
      // the session, never the body. Legs come from today's board.
      if (path.startsWith('/api/ticket/')) {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (!user.legalAccepted) return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
        const entitlement = payments.entitlementFor(user.id);
        if (!entitlement) return json(res, 403, { error: 'paid_plan_required',
          label: 'Ticket tools need a paid plan. Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.' });
        if (path === '/api/ticket/fixtures' && req.method === 'GET')
          return json(res, 200, ticketTools.fixtures(url.searchParams.get('q') || '', entitlement.tier));
        if (path === '/api/ticket/bundle-contract' && req.method === 'GET')
          return json(res, 200, ticketTools.bundleContract());
        if (path === '/api/ticket/screenshot-import' && req.method === 'GET')
          return json(res, 200, ticketTools.screenshotShape());
        if (path === '/api/ticket/preview' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const r = ticketTools.preview(body.tool, body.args, user.id);
          return json(res, r.http, r.body);
        }
        if (path === '/api/ticket/execute' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const r = ticketTools.execute(body.tool, body.args,
            { card: body.card, idempotencyKey: body.idempotencyKey, userId: user.id, tier: entitlement.tier });
          if (r.http === 200 && body.tool === 'importSlip') {
            dashboard.recordImport(user.id, { source: 'ticket-tools', tool: 'importSlip',
              legCount: Array.isArray(r.body?.result?.legs) ? r.body.result.legs.length : null });
          }
          return json(res, r.http, r.body);
        }
        return json(res, 404, { error: 'not_found' });
      }
      if (path === '/api/challenge/categories') {
        return json(res, 200, { categories: CHALLENGE_CATEGORIES, prizeMultipliers: PRIZE_MULTIPLIERS, maxPerDay: 5 });
      }
      if (path === '/api/challenge/submit' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        if (stopped('feature:challenge')) return stoppedReply(res, 'feature:challenge');
        // SEC-013: tier is a privilege field. It comes from the
        // server entitlement for the verified session only; any
        // tier named in the body is overwritten, never trusted.
        // No paid entitlement means Free Trial practice entry.
        const entitlement = payments.entitlementFor(a.userId);
        a.body.tier = entitlement ? entitlement.tier : 'free-trial';
        if (!flagOn('challenge', { id: a.userId })) return flagOffReply(res, 'challenge');
        const result = challenge().submit(a.body);
        return json(res, result.ok ? 201 : 422, result);
      }
      if (path === '/api/challenge/leaderboard' && req.method === 'GET') {
        const period = url.searchParams.get('period') || 'day';
        const category = url.searchParams.get('category') || null;
        // B51: score from scored records first, exact leg identity
        // only. Unmatched legs stay pending and score 0. The run
        // is idempotent, so a read can safely trigger it and the
        // board never waits on a separate operator step.
        const scored = loadScoredRecords({ runsDir: runsDir ?? findRunsDir(env) });
        const store = challenge();
        const run = store.settleFromScoredRecords(scored.records);
        const board = store.leaderboard({ period, category });
        return json(res, 200, { ...board, settlement: { ...board.settlement,
          source: scored.source, scoredDays: scored.scoredDays,
          latestScoredDate: scored.latestScoredDate,
          recordCount: scored.recordCount, run } });
      }
      if (path === '/api/challenge/status' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const scored = loadScoredRecords({ runsDir: runsDir ?? findRunsDir(env) });
        const store = challenge();
        store.settleFromScoredRecords(scored.records);
        const entries = store.list({ userId: user.id }).map((e) => ({
          id: e.id, category: e.category, totalOdds: e.totalOdds,
          status: e.status, points: e.points,
          effectiveOdds: e.effectiveOdds, settledAt: e.settledAt,
          submittedAt: e.submittedAt, practice: e.practice,
          legResults: e.legResults, settlement: e.settlement ?? null,
        }));
        return json(res, 200, { entries,
          source: scored.source, latestScoredDate: scored.latestScoredDate,
          note: 'Pending means no exact scored record for a leg yet. '
            + 'Pending entries score 0 and no winner is invented.' });
      }
      if (path === '/api/code-hub/categories') return json(res, 200, { categories: CODE_CATEGORIES });
      if (path === '/api/code-hub' && req.method === 'GET') {
        const entries = codeHub().list({ search: url.searchParams.get('search') || undefined, sort: url.searchParams.get('sort') || 'newest' })
          .map(({ submitterId, reports, moderationHistory, moderatedBy, ...rest }) => rest);
        return json(res, 200, { entries });
      }
      if (path === '/api/code-hub' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        if (stopped('feature:code-hub')) return stoppedReply(res, 'feature:code-hub');
        if (!flagOn('code-hub', { id: a.userId })) return flagOffReply(res, 'code-hub');
        try { return json(res, 201, { entry: codeHub().submit(a.body) }); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      if (path === '/api/code-hub/report' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        try { return json(res, 200, codeHub().report(a.body.id, { reporterId: a.body.reporterId, reason: a.body.reason })); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      if (path === '/api/rewards') {
        return json(res, 200, { streakLadder: STREAK_LADDER, redeem: REDEEM_CATALOGUE, earnRules: EARN_RULES });
      }
      if (path === '/api/rewards/earn' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        if (!flagOn('loyalty', { id: a.userId })) return flagOffReply(res, 'loyalty');
        // Referral points are system granted after a verified
        // first paid pass. A caller naming the action earns
        // nothing by self-report.
        if (a.body?.action === 'referral') {
          return json(res, 422, { error: 'referral_points_system_granted' });
        }
        try { return json(res, 201, loyalty.earn(a.body)); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      // CP-28: own balance, streak and catalogue in one read.
      // Identity comes from the verified session only, so a caller
      // can never read another account by naming it.
      if (path === '/api/rewards/account' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { ...loyalty.getAccount(user.id), redeem: REDEEM_CATALOGUE,
          label: 'Points for participation only. No cash, betting credit or odds boost can be redeemed.' });
      }
      // CP-28: redeem by the published catalogue rules. The cost is
      // fixed by the catalogue, never caller-set, and the ledger
      // refuses cash items, spent windows and thin balances. A
      // replayed idempotency key returns the first entry and
      // debits nothing twice.
      if (path === '/api/rewards/redeem' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        if (!flagOn('loyalty', { id: a.userId })) return flagOffReply(res, 'loyalty');
        const extra = unknownFields(a.body, ['userId', 'itemId', 'idempotencyKey']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        if (typeof a.body.itemId !== 'string' || !a.body.itemId
          || typeof a.body.idempotencyKey !== 'string' || !a.body.idempotencyKey) {
          return json(res, 422, { error: 'invalid_request',
            message: 'itemId and idempotencyKey are required' });
        }
        try {
          const r = loyalty.redeem({ userId: a.userId, itemId: a.body.itemId,
            idempotencyKey: a.body.idempotencyKey });
          return json(res, r.duplicate ? 200 : 201, { ok: true, duplicate: r.duplicate,
            item: r.item, entry: r.entry, balanceAfter: r.entry.balanceAfter,
            fulfilmentCode: r.fulfilmentCode
              || `LOY-${r.entry.hash.slice(0, 12).toUpperCase()}` });
        } catch (e) {
          return json(res, e.code === 'INSUFFICIENT_POINTS' ? 402 : 422,
            { error: e.code || 'invalid', message: e.message });
        }
      }
      if (path === '/referral' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(referralPage());
      }
      if (path === '/cancel' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(cancelPage());
      }
      // CP-17: trust pages, public and static. Draft legal text,
      // labelled draft on every page. No help line is printed
      // until a contact is verified.
      if (path === '/api/trust' && req.method === 'GET') return json(res, 200, trustIndex());
      if (path === '/trust' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(trustPage());
      }
      if (path === '/responsible-play' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(responsiblePlayPage());
      }
      if (path === '/terms' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(termsPage());
      }
      if (path === '/privacy' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(privacyPage());
      }
      if (path === '/refunds' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(refundsPage());
      }
      // CP-07 and CP-20: public scored record and calibration,
      // from scored records only, misses included, interim claim
      // until 30 scored days. No account, nothing stored.
      if (path === '/api/record' && req.method === 'GET') {
        // Lane800: the feed assessment gets its production caller
        // here, beside the load gate, so freshness and publishable
        // are judged on the same record the route serves. Lagos
        // today, never the host day.
        const record = loadPublicRecord({ runsDir: runsDir ?? findRunsDir(env) });
        const parts = new Intl.DateTimeFormat('en-CA',
          { timeZone: 'Africa/Lagos', year: 'numeric',
            month: '2-digit', day: '2-digit' }).formatToParts(now());
        const part = (type) => parts.find((p) => p.type === type).value;
        const today = `${part('year')}-${part('month')}-${part('day')}`;
        return json(res, 200,
          { ...record, feedAssessment: assessPublicRecordFeed(record, { today }) });
      }
      if (path === '/record' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(recordPage(loadPublicRecord({ runsDir: runsDir ?? findRunsDir(env) })));
      }
      if (path === '/live-scores' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(liveScoresPage());
      }
      if (path === '/api/live-scores' && req.method === 'GET') return json(res, 200, product.liveScores());
      // CP-02: free guest conversion, one a day, no sign up. The
      // visitor key is a hash of address plus browser string. The
      // raw values never reach the product layer or the store.
      // Forwarded headers are not trusted here, so a caller cannot
      // mint a fresh identity by setting one. The CP-39 gate above
      // limits this route locally; trusted edge identity replaces
      // the address seam at deploy.
      if (path === '/api/convert/guest' && (req.method === 'GET' || req.method === 'POST')) {
        const visitorKey = createHash('sha256')
          .update(`${req.socket?.remoteAddress || 'unknown'}|${String(req.headers['user-agent'] || '').slice(0, 200)}`)
          .digest('hex');
        if (req.method === 'GET') return json(res, 200, product.guestStatus(visitorKey));
        if (stopped('feature:conversion')) return stoppedReply(res, 'feature:conversion');
        if (!flagOn('conversion', null)) return flagOffReply(res, 'conversion');
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['idempotencyKey', 'targetBookmaker', 'legs']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = await product.guestConvert(visitorKey, body);
        return json(res, r.ok ? 200 : r.reason === 'guest_daily_cap_reached' ? 429 : r.reason === 'conversion_in_progress' ? 409 : 422, r);
      }
      // CP-04: shareable slip image. Stateless PNG from an
      // allowlist, no account, nothing stored, no bookmaker call.
      // Code and odds are as supplied and labelled not verified.
      if (path === '/api/share-card' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['title', 'bookmaker', 'code', 'legs', 'totalOdds']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = normalizeShareCard(body);
        if (!r.ok) return json(res, 422, r);
        const png = renderShareCardPng(r.card);
        res.writeHead(200, { 'content-type': 'image/png',
          'content-disposition': 'attachment; filename="defter-share-card.png"',
          'cache-control': 'no-store', 'content-length': png.length });
        return res.end(png);
      }
      // CP-09 and CP-10: merge and split supplied legs. Stateless,
      // no account, nothing stored, no bookmaker call, no code minted.
      if (path === '/api/slip/merge' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['slips']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = mergeSlips(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/slip/split' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['code', 'legs', 'mode', 'parts', 'targetOdds']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = splitSlip(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // CP-03 and CP-06: view a supplied slip as readable text and
      // compare source and target odds side by side. Stateless, no
      // account, nothing stored, no bookmaker call, no code minted.
      if (path === '/api/slip/view' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['code', 'bookmaker', 'legs', 'referenceId', 'codeIssuedAt']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = viewSlip(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/slip/compare-odds' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['source', 'target']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = compareOdds(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // CP-14: slip photo input. The user pastes the text their
      // phone read from the screenshot; selections come back for
      // confirmation, unread lines are named, nothing is stored,
      // no OCR runs here and no code is minted.
      if (path === '/api/slip/photo-text' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['text', 'bookmaker']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = parseSlipPhotoText(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // CP-23: tipster fan out. One supplied slip becomes a pack
      // with a share card payload per listed bookmaker plus
      // Telegram, WhatsApp and X text. No code is minted, the
      // source code rides on its own bookmaker only, Betway refused, no link offered.
      if (path === '/api/slip/fan-out' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['code', 'bookmaker', 'title', 'legs', 'targets']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = tipsterFanOut(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // CP-26: margin transparency. Supplied prices for one market
      // at listed bookmakers, ranked by margin cost per 1,000
      // naira, method and source stated. Nothing stored, no
      // bookmaker call, prices labelled as supplied.
      if (path === '/api/research/margin' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['game', 'market', 'quotes']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = marginTransparency(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // CP-25: most loaded codes of the day. Supplied popular
      // slips ranked by supplied loads, labelled other players
      // slips, conversion pack per slip, no code minted and
      // nothing fetched from a bookmaker list.
      if (path === '/api/slip/popular' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['date', 'slips']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = popularCodes(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // BG-03: best price before booking. Per book prices from
      // bundle or conversion data only, best flagged, stale
      // labelled, nothing fetched or invented. Subscriber surface:
      // signed in with current legal acceptance, like the dashboard.
      // Stateless, so no account data is read, stored or returned.
      if (path === '/api/slip/best-price' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (!user.legalAccepted)
          return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['sourceBookmaker', 'legs', 'slip']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = bestPriceTable(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // BG-05: bonus real value calculator. Terms as supplied,
      // stateless, no account, nothing stored, no bookmaker call.
      if (path === '/api/bonus/real-value' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['bonusNaira', 'depositNaira', 'wageringMultiple', 'wageringBase', 'minOdds', 'maxStakeNaira', 'expiryDays', 'marginPct']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = bonusRealValue(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      // BG-06 tilt warning and BG-01 bankroll guardrail. Supplied
      // numbers only, stateless, no account, nothing stored, no
      // bookmaker call. They warn and suggest a pause only.
      if (path === '/api/guardrail/tilt-check' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['usualUnitNaira', 'plannedStakeNaira', 'recent']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = tiltCheck(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/guardrail/bankroll' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const extra = unknownFields(body, ['bankrollNaira', 'unitPct', 'dailyLossLimitPct', 'todayLossNaira', 'losingRun', 'plannedStakeNaira']);
        if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
        const r = bankrollGuardrail(body);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/bookmakers/wall' && req.method === 'GET') return json(res, 200, product.bookmakerWall());
      // CP-15 and CP-16: supported list with per route flags and
      // market carry over, read from the same mapping table the
      // conversion service uses. Public, read only, no user data.
      if (path === '/api/bookmakers/coverage' && req.method === 'GET') return json(res, 200, product.bookmakerCoverage());
      if (path === '/bookmakers' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(product.bookmakersPage());
      }
      if (path === '/api/billing/cancel-info' && req.method === 'GET') return json(res, 200, product.cancelInfo());
      if (path.startsWith('/api/trial') || path.startsWith('/api/referral')
        || path === '/api/founding' || path === '/api/billing/cancel'
        || path === '/api/billing/credit-claim'
        || path === '/api/convert/fan-out' || path === '/api/convert/fan-out/job'
        || path === '/api/live-scores/track'
        || path.startsWith('/api/live-scores/watch')
        || path === '/api/live-scores/unwatch' || path === '/api/live-scores/poll') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (path === '/api/trial' && req.method === 'GET') return json(res, 200, product.trialStatus(user.id));
        if (path === '/api/referral' && req.method === 'GET') { const referral = product.referral(user.id); await product.flushReferralEmails({ limit: 2, userIds: [user.id] }); return json(res, 200, referral); }
        if (path === '/api/founding' && req.method === 'GET') return json(res, 200, product.foundingFor(user.id));
        if (path === '/api/convert/fan-out/job' && req.method === 'GET') {
          const r = product.fanOutJob(user.id, url.searchParams.get('id') || '');
          return json(res, r.ok ? 200 : 404, r);
        }
        if (path === '/api/live-scores/watches' && req.method === 'GET')
          return json(res, 200, product.trackingWatches(user.id));
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        if (path === '/api/trial/start' && req.method === 'POST') {
          const r = product.startTrial(user.id);
          return json(res, r.ok ? 201 : 422, r);
        }
        if (path === '/api/referral/claim' && req.method === 'POST') {
          const r = product.claimReferral(user.id, body.code);
          return json(res, r.ok ? 200 : 422, r);
        }
        if (path === '/api/billing/cancel' && req.method === 'POST') {
          // Decision 48 hard wall: no self-serve cancel exists. The
          // request opens a support thread with a structured
          // reason, entitlement is untouched.
          const extra = unknownFields(body, ['reason']);
          if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
          const r = product.requestCancel(user.id, { reason: body.reason ?? null });
          return json(res, r.reason === 'cancel_reason_unknown' ? 422 : 403, r);
        }
        if (path === '/api/billing/credit-claim' && req.method === 'POST') {
          const extra = unknownFields(body, ['receiptReference', 'reason', 'detail']);
          if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
          const r = product.creditClaim(user.id, body);
          return json(res, r.ok ? 201 : 422, r);
        }
        if (path === '/api/live-scores/track' && req.method === 'POST') {
          const r = await product.liveScoresTracked(body.legs);
          return json(res, 200, r);
        }
        // CP-11: tracking alerts on supplied legs, own watches only.
        if (path === '/api/live-scores/watch' && req.method === 'POST') {
          const extra = unknownFields(body, ['legs', 'channels', 'code']);
          if (extra.length) return json(res, 422, { ok: false, reason: 'unknown_fields', fields: extra });
          const r = product.trackingWatch(user.id, body);
          return json(res, r.ok ? 201 : 422, r);
        }
        if (path === '/api/live-scores/unwatch' && req.method === 'POST') {
          const r = product.trackingUnwatch(user.id, String(body.id || ''));
          return json(res, r.ok ? 200 : 404, r);
        }
        if (path === '/api/live-scores/poll' && req.method === 'POST') {
          const r = await product.trackingPoll(user.id);
          return json(res, 200, r);
        }
        if (path === '/api/convert/fan-out/job' && req.method === 'POST') {
          if (stopped('feature:conversion')) return stoppedReply(res, 'feature:conversion');
          if (!flagOn('conversion', user)) return flagOffReply(res, 'conversion');
          const entitlement = payments.entitlementFor(user.id);
          const r = product.startFanOutJob(user.id,
            entitlement ? entitlement.tier : 'free-trial', body);
          if (r.ok) dashboard.recordUsage(user.id, 'conversion', { source: 'web',
            mode: 'fan-out-job', jobId: r.job?.id || null,
            targetBookmakers: Array.isArray(body.targetBookmakers) ? body.targetBookmakers : null,
            legCount: Array.isArray(body.legs) ? body.legs.length : null });
          return json(res, r.ok ? 202 : 422, r);
        }
        if (path === '/api/convert/fan-out' && req.method === 'POST') {
          if (stopped('feature:conversion')) return stoppedReply(res, 'feature:conversion');
          if (!flagOn('conversion', user)) return flagOffReply(res, 'conversion');
          const entitlement = payments.entitlementFor(user.id);
          const r = await product.convertFanOut(user.id,
            entitlement ? entitlement.tier : 'free-trial', body);
          if (r.ok) dashboard.recordUsage(user.id, 'conversion', { source: 'web',
            mode: 'fan-out', status: r.status || null,
            directions: (r.directions || []).map((d) => ({ targetBookmaker: d.targetBookmaker, status: d.status })),
            legCount: Array.isArray(body.legs) ? body.legs.length : null });
          return json(res, r.ok ? 200 : 422, r);
        }
        return json(res, 404, { error: 'not_found' });
      }
      if (path.startsWith('/api/dashboard')) {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        // Legal gate (D27): data rights and safety routes stay open,
        // the dashboard itself needs the current legal version accepted.
        const legalOpen = path === '/api/dashboard/export' || path === '/api/dashboard/account'
          || path === '/api/dashboard/conversations' || path === '/api/dashboard/conversations/export'
          || path === '/api/dashboard/pause' || path === '/api/dashboard/self-exclude';
        if (!legalOpen && !user.legalAccepted)
          return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
        if (path === '/api/dashboard' && req.method === 'GET') {
          const d = dashboard.get(user.id);
          // Reads follow Neon writes (PR1211+1212): overlay Neon
          // settings for Clerk users, never present stale local.
          if (vendors.databaseConfigured) {
            const identity = auth.identityFor(user.id);
            if (identity?.clerkId) {
              const r = await neonSettings.get(identity.clerkId);
              if (!r.ok) return json(res, 503, { ok: false, reason: 'database_unavailable' });
              d.settings = r.settings;
              if (d.profile) d.profile.displayName = r.displayName;
            }
          }
          return json(res, 200, d);
        }
        // CP-12: bankroll ledger. User-reported codes, stakes and
        // results only. The ledger never holds money.
        if (path === '/api/dashboard/bankroll' && req.method === 'GET')
          return json(res, 200, ledger.bankroll(user.id));
        // BG-04: personal records from own settled ledger history
        // only, chosen period, honest empty state.
        if (path === '/api/dashboard/personal-records' && req.method === 'GET') {
          const r = ledger.personalRecords(user.id, {
            from: url.searchParams.get('from'),
            to: url.searchParams.get('to') });
          return json(res, r.ok ? 200 : 422, r);
        }
        // BG-01 and BG-06 signed-in guardrails. Today loss, losing
        // run and recent bets come from the own ledger and saved
        // limits. Only a planned stake may be supplied, so typed
        // history refuses as an unknown field.
        if (path === '/api/dashboard/guardrails' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const extra = unknownFields(body, ['plannedStakeNaira']);
          if (extra.length) return json(res, 422, { ok: false, reason: 'unknown_fields', fields: extra });
          let settingsOverride;
          if (vendors.databaseConfigured) {
            const identity = auth.identityFor(user.id);
            if (identity?.clerkId) {
              const nr = await neonSettings.get(identity.clerkId);
              if (!nr.ok) return json(res, 503, { ok: false, reason: 'database_unavailable' });
              settingsOverride = nr.settings;
            }
          }
          const r = ledger.guardrails(user.id, body, settingsOverride);
          return json(res, r.ok ? 200 : 422, r);
        }
        if (path === '/api/dashboard/bankroll' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const extra = unknownFields(body, ['code', 'bookmaker', 'stakeNaira', 'combinedOdds', 'idempotencyKey', 'market', 'closingOdds']);
          if (extra.length) return json(res, 422, { ok: false, reason: 'unknown_fields', fields: extra });
          const r = ledger.addBankroll(user.id, body);
          return json(res, r.ok ? 201 : 422, r);
        }
        if (path === '/api/dashboard/bankroll/settle' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const extra = unknownFields(body, ['id', 'result', 'returnedNaira', 'closingOdds']);
          if (extra.length) return json(res, 422, { ok: false, reason: 'unknown_fields', fields: extra });
          const r = ledger.settleBankroll(user.id, body);
          return json(res, r.ok ? 200 : r.reason === 'entry_not_found' ? 404 : 422, r);
        }
        if (path === '/api/dashboard/bankroll/delete' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const r = ledger.deleteBankroll(user.id, body);
          return json(res, r.ok ? 200 : 404, r);
        }
        if (path === '/api/dashboard/strategy-builder' && req.method === 'POST') {
          // Charged research: identity and tier come from the session
          // entitlement only. Insufficient balance refuses at 402 and
          // charges nothing; a built slip is charged on the ledger.
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const r = dashboard.buildStrategy(user.id, body);
          return json(res, r.ok ? 201 : r.reason === 'insufficient_research_balance' ? 402 : 422, r);
        }
        if (path === '/api/dashboard/settings' && req.method === 'GET') {
          // Identity-scoped authority (Peter gate, 30 Dec 2026): a
          // Clerk identity reads Neon and a Neon failure is 503,
          // never stale local. A local identity reads its own local
          // dashboard record scoped to user.id, database or not.
          const identity = vendors.databaseConfigured
            ? auth.identityFor(user.id) : null;
          if (!identity?.clerkId) {
            const d = dashboard.get(user.id);
            return json(res, 200, { ok: true, settings: d.settings,
              displayName: d.profile.displayName });
          }
          const r = await neonSettings.get(identity.clerkId);
          return json(res, r.ok ? 200 : 503, r);
        }
        if (path === '/api/dashboard/settings' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          // Identity-scoped authority (Peter gate, 30 Dec 2026): a
          // Clerk identity writes Neon only, no silent local
          // fallback and no dual write, and a Neon failure is 503.
          // A local identity writes its own local dashboard record
          // scoped to user.id. Validation runs before any database
          // call, so a body userId is refused with zero calls.
          const identity = vendors.databaseConfigured
            ? auth.identityFor(user.id) : null;
          if (!identity?.clerkId) {
            const r = dashboard.updateSettings(user.id, body); return json(res, r.ok ? 200 : 422, r);
          }
          const tier = payments.entitlementFor(user.id)?.tier || 'free-trial';
          const v = validateSettings(body, tier);
          if (!v.ok) return json(res, 422, v);
          const r = await neonSettings.update(identity.clerkId, v);
          return json(res, r.ok ? 200 : 503, r);
        }
        if (path === '/api/dashboard/pause' && req.method === 'POST') return json(res, 200, dashboard.pause(user.id));
        if (path === '/api/dashboard/self-exclude' && req.method === 'POST') return json(res, 200, dashboard.selfExclude(user.id));
        if (path === '/api/dashboard/export' && req.method === 'GET') return json(res, 200, dashboard.exportData(user.id));
        if (path === '/api/dashboard/account' && req.method === 'DELETE') return json(res, 200, dashboard.deleteAccount(user.id));
        if (path === '/api/dashboard/conversations/export' && req.method === 'GET') return json(res, 200, dashboard.exportConversations(user.id));
        if (path === '/api/dashboard/conversations' && req.method === 'DELETE') return json(res, 200, dashboard.deleteConversations(user.id));
        return json(res, 404, { error: 'not_found' });
      }
      if (path === '/api/billing/how-it-works') return json(res, 200, billing.howBillingWorks());
      if (path.startsWith('/api/billing/webhook/') && req.method === 'POST') {
        const provider = path.split('/').pop();
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const signature = (provider === 'bachs' ? req.headers['x-bachs-signature']
          : provider === 'second-ngn' ? req.headers['verif-hash']
            : req.headers['x-paystack-signature']) || '';
        const r = await withReferralSettlement(billing.handleWebhook(req.rawBody, signature, { provider }), 'webhook');
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path.startsWith('/api/billing/')) {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (path === '/api/billing/subscription') {
          premiumBenefitSource(user.id, 'merch');
          return json(res, 200, billing.subscriptionScreen(user.id));
        }
        if (path === '/api/billing/snapshot') {
          premiumBenefitSource(user.id, 'merch');
          return json(res, 200, billing.snapshot(user.id));
        }
        if (path === '/api/billing/audit') return json(res, 200, { events: billing.billingAudit(user.id) });
        if (path === '/api/billing/pending') return json(res, 200, billing.pendingPaymentScreen(url.searchParams.get('reference')));
        if (path === '/api/billing/checkout' && req.method === 'POST') {
          if (stopped('feature:payments')) return stoppedReply(res, 'feature:payments');
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          if (!user.legalAccepted) return json(res, 403, { error: 'legal_acceptance_required', legalVersion: LEGAL_VERSION });
          if (body.country !== undefined && !countryGate({ country: body.country }).allowed)
            return json(res, 422, { error: 'country_blocked', reason: countryGate({ country: body.country }).reason });
          const extra = unknownFields(body, ['tier', 'days', 'provider', 'country', 'fx']);
          if (extra.length) return json(res, 422, { error: 'unknown_fields', fields: extra });
          if (!flagOn('payments', user)) return flagOffReply(res, 'payments');
          const r = await billing.startCheckout({ userId: user.id, email: user.email, tier: body.tier, days: body.days, provider: body.provider, fx: body.fx });
          return json(res, r.ok ? 201 : 422, r);
        }
        return json(res, 404, { error: 'not_found' });
      }
      return json(res, 404, { error: 'not_found' });
    } catch {
      // Generic error only: internal detail could carry board
      // content, a code or caller input a tier may not see.
      return json(res, 500, { error: 'server_error' });
    }
  });
  server.draining = false;
  server.flushSubscriberStorage = flushStorage;
  server.goat = {
    db, auth, payments, billing, vendors, dashboard, chatTelegram, product, ledger,
    storage: subscriberStorage ? {
      mode: subscriberStorage.mode,
      label: subscriberStorage.label,
      get version() { return storageVersion; },
      get error() { return storageError; },
      flush: flushStorage,
    } : {
      mode: db.mode,
      label: 'Local development only',
      version: null,
      error: null,
      flush: flushStorage,
    },
  };
  const referralTimer = setInterval(() => {
    try {
      product.settleAllPendingReferrals();
      product.flushReferralEmails({ limit: 20 }).catch(() => { /* next timer retries */ });
    } catch { /* next read retries */ }
  }, 15 * 60e3);
  referralTimer.unref?.();
  server.on('close', () => { clearInterval(referralTimer); db.close?.(); });
  return server;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8788);
  const host = process.env.HOST || '127.0.0.1';
  const server = createApp();
  installGracefulShutdown(server);
  server.listen(port, host, () => console.log(`GOAT AI public app http://${host}:${port}`));
}
