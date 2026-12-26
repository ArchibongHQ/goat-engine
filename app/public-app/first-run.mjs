// First-run wiring for the public app: Q84 first ten minutes,
// Q86 web push shape (PWA shell lives in refill2.mjs), Q19 Free Trial conversion
// preview. The pure logic already lives in the Q-queue and trial
// slices; this module is the call site that serves it. Nothing here
// moves money, holds a secret, or calls a vendor. Push sending and
// trial persistence stay gated on deploy (HTTPS, VAPID keys through
// Secure Vault, Neon), and every gated piece says so in its payload.
import { STEPS, BUDGET_MS, BILLING_TRUST, nextStep, onboardingProgress }
  from '../qqueue/ux-eng-legal/src/onboarding.mjs';
import { cacheDecision, offlineReport, NATIVE_APP_GATE }
  from '../qqueue/ux-eng-legal/src/pwa.mjs';
import { createTrialPreview } from '../trial-lifecycle/src/index.mjs';

// Plain step labels for the page. Hrefs land on the screen that
// completes the step, so a new user is never told to hunt.
const STEP_META = Object.freeze({
  'sign-in': { label: 'Create your account or sign in', href: '#account' },
  'age-consent': { label: 'Confirm you are 18 or older and accept the Terms', href: '#account' },
  'trial-pick': { label: 'See your coded 3 odds code. Free Trial is one coded 3 odds opportunity in total. Days with no code before your first coded day do not use it up. Your first coded day is your only chance to reveal it, and it expires at the end of that Lagos board date. If you miss that day, there is no second chance. A replacement board on the same date is the same coded day.', href: '#board' },
  upgrade: { label: 'Compare plans with exact prices', href: '#home' },
  'how-billing-works': { label: 'Read how billing works (under a minute)', href: '#help' },
  payment: { label: 'Pay for a pass', href: '#account' },
  'your-codes': { label: 'Copy your codes from your dashboard', href: '#dashboard' },
});

// Q84: progress is derived from account state the server already
// knows, never from a client claim. Anonymous callers get the map
// with nothing done, so the page can show the road before sign-in.
export function onboardingPayload({ user = null, entitlement = null } = {}) {
  const done = [];
  if (user) done.push('sign-in', 'trial-pick');
  if (user?.legalAccepted) done.push('age-consent');
  if (entitlement) done.push('upgrade', 'how-billing-works', 'payment', 'your-codes');
  const current = STEPS.find((s) => !done.includes(s)) || 'your-codes';
  const ctx = {
    age18: Boolean(user?.legalAccepted),
    trialEligible: !entitlement,
    billingUnderstood: Boolean(entitlement),
  };
  return {
    steps: STEPS.map((id) => ({ id, ...STEP_META[id], done: done.includes(id) })),
    current,
    next: nextStep(current, ctx),
    progress: onboardingProgress(done),
    budgetMs: BUDGET_MS,
    budgetNote: 'Subscribe in under 3 minutes on mobile. First value in under 10 minutes.',
    billingTrust: BILLING_TRUST,
    signedIn: Boolean(user),
    tier: entitlement ? entitlement.tier : 'free-trial',
  };
}

export { cacheDecision, offlineReport };

// Q86 push wiring shape. Subscriptions are stored per user in
// memory (persistence gated on Neon). The VAPID public key comes
// from env at deploy; unset means push is not configured and the
// config endpoint says so instead of pretending. A private key is
// never accepted, stored, or returned here.
// Bounds (B18): the store is in memory, so cap it per user, and
// refuse endpoints the future sender must never call (credentials
// in the URL, local or private hosts) plus malformed keys. A real
// push endpoint is a public https URL from a push service, and the
// keys are short base64url strings.
const PUSH_MAX_PER_USER = 10;
const PUSH_MAX_ENDPOINT = 2048;
const PUSH_KEY = /^[A-Za-z0-9_-]{8,256}$/;
const privateHost = (host) => {
  const h = host.toLowerCase().replace(/^\[|\]$/g, '');
  if (h === 'localhost' || h.endsWith('.localhost') || h === '::1') return true;
  const v4 = h.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (!v4) return h.startsWith('fe80:') || h.startsWith('fc') && h.includes(':')
    || h.startsWith('fd') && h.includes(':');
  const [a, b] = [Number(v4[1]), Number(v4[2])];
  return a === 0 || a === 10 || a === 127 || (a === 169 && b === 254)
    || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168);
};

export function createPushStore({ env = process.env } = {}) {
  const byUser = new Map(); // userId -> Map(endpoint -> subscription)
  return {
    config() {
      const vapidPublicKey = String(env.GOAT_VAPID_PUBLIC_KEY || '').trim() || null;
      return {
        configured: Boolean(vapidPublicKey),
        vapidPublicKey,
        permissionRule: 'Ask for notification permission after first value, never on first load.',
        gated: vapidPublicKey ? null
          : 'Web push sending is gated on deploy: HTTPS origin plus VAPID keys through Secure Vault. Subscriptions can be stored now; nothing is sent yet.',
        nativeAppGate: NATIVE_APP_GATE,
      };
    },
    subscribe(userId, subscription) {
      const endpoint = subscription?.endpoint;
      const p256dh = subscription?.keys?.p256dh;
      const auth = subscription?.keys?.auth;
      if (typeof endpoint !== 'string' || endpoint.length > PUSH_MAX_ENDPOINT)
        return { ok: false, reason: 'invalid_endpoint' };
      let url;
      try { url = new URL(endpoint); } catch { return { ok: false, reason: 'invalid_endpoint' }; }
      if (url.protocol !== 'https:') return { ok: false, reason: 'endpoint_must_be_https' };
      if (url.username || url.password || privateHost(url.hostname))
        return { ok: false, reason: 'endpoint_not_public' };
      if (!p256dh || !auth) return { ok: false, reason: 'keys_required' };
      if (!PUSH_KEY.test(p256dh) || !PUSH_KEY.test(auth))
        return { ok: false, reason: 'keys_invalid' };
      // Store only the push shape. Anything else the client sends
      // (a private key, a token) is dropped, never persisted.
      const clean = { endpoint, keys: { p256dh, auth } };
      if (!byUser.has(userId)) byUser.set(userId, new Map());
      const subs = byUser.get(userId);
      if (!subs.has(endpoint) && subs.size >= PUSH_MAX_PER_USER)
        return { ok: false, reason: 'too_many_subscriptions' };
      subs.set(endpoint, clean);
      return { ok: true, subscriptions: subs.size, sending: 'gated_until_deploy' };
    },
    unsubscribe(userId, endpoint) {
      const subs = byUser.get(userId);
      const removed = subs && typeof endpoint === 'string' ? subs.delete(endpoint) : false;
      return { ok: true, removed, subscriptions: subs ? subs.size : 0 };
    },
    count(userId) { return byUser.get(userId)?.size || 0; },
    list(userId) { return [...(byUser.get(userId)?.values() || [])]
      .map((s) => ({ endpoint: s.endpoint })); },
    eraseUser(userId) { return byUser.delete(userId); },
  };
}

// Q19: one Free Trial conversion preview per trial, per-leg report,
// no code minted, no quota charged. Double opt-in first (lead
// capture placeholder: the token goes to the signed-in user here;
// the email send is gated on the sending domain). The trial window
// starts when opt-in is confirmed, which is the activation record
// until Neon persistence lands. Paid tiers are refused by the
// preview module itself.
export function createTrialPreviewWiring({ now = () => Date.now(), trialWindow = null } = {}) {
  const activatedAt = new Map(); // userId -> ms, set on opt-in confirm
  const preview = createTrialPreview({
    // Local leg shape check only. No bookmaker is called and no
    // availability is claimed: ok means the leg is well formed and
    // the market name carries over. Live availability is gated on
    // the conversion adapters and counsel clearance.
    previewLeg: async ({ fixtureId, market, selection }) => {
      const wellFormed = [fixtureId, market, selection].every((v) => typeof v === 'string' && v.trim());
      return wellFormed
        ? { ok: true, targetMarket: market, flags: ['preview-only', 'availability-not-checked-live'] }
        : { ok: false, targetMarket: null, flags: ['leg-incomplete'] };
    },
  });
  return {
    requestOptIn: (userId) => preview.requestOptIn(userId),
    confirmOptIn(userId, token) {
      const r = preview.confirmOptIn(userId, token);
      if (r.status === 'opted-in' && !activatedAt.has(userId)) activatedAt.set(userId, now());
      return { ...r, trialDays: 1, note: 'One conversion preview in your trial. No code is minted and no quota is charged.' };
    },
    async preview({ user, entitlement, legs, idempotencyKey }) {
      // Real trial window wins when the product trial was started;
      // otherwise the opt-in confirm time is the activation record.
      const win = !entitlement && trialWindow ? trialWindow(user.id) : null;
      const start = win ? win.startedAt : activatedAt.get(user.id);
      const synth = entitlement
        ? { userId: user.id, tier: entitlement.tier, activatedAt: entitlement.grantedAt, expiresAt: entitlement.expiresAt }
        : {
          userId: user.id,
          tier: 'free_trial',
          activatedAt: start ? new Date(start).toISOString() : new Date(now()).toISOString(),
          expiresAt: win ? new Date(win.expiresAt).toISOString()
            : new Date((start || now()) + 24 * 3600e3).toISOString(),
        };
      const r = await preview.preview({
        entitlement: synth, legs, idempotencyKey, now: new Date(now()),
      });
      return { ...r, upgrade: r.status === 'preview'
        ? 'That was your one preview. Subscribe to convert codes for real.'
        : undefined };
    },
  };
}
