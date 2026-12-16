// Local beta services: auth, payments, database.
// Vendor accounts exist (Clerk, Neon, Paystack, Bachs, Resend, Upstash,
// Sentry, R2); their keys plug in through env at deploy, never in code.
// Until then these local placeholders run the same flows end to end:
// register, sign in, checkout, signed webhook, entitlement, chat gate.
// No real money, no subscriber data, no network calls.
import { createHash, createHmac, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

export const VENDOR_SLOTS = Object.freeze({
  auth: ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET'],
  database: ['DATABASE_URL', 'DATABASE_URL_DIRECT'],
  payments: ['PAYSTACK_SECRET_KEY', 'NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY', 'BACHS_API_KEY', 'BACHS_WEBHOOK_SECRET'],
  email: ['RESEND_API_KEY'],
  cache: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  errors: ['SENTRY_DSN'],
  storage: ['R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_BUCKET', 'R2_ENDPOINT'],
  ai: ['GEMINI_API_KEY', 'DEEPSEEK_API_KEY'],
});

// Reports only whether each vendor slot is configured. Values never leave.
export function vendorStatus(env = process.env) {
  return Object.fromEntries(Object.entries(VENDOR_SLOTS).map(([group, names]) => [
    group,
    { configured: names.every((n) => Boolean(env[n])), slots: names, mode: names.every((n) => Boolean(env[n])) ? 'vendor' : 'local-placeholder' },
  ]));
}

const emptyDb = () => ({ users: [], sessions: [], checkouts: [], entitlements: [], webhookEvents: [], audit: [] });

// Local database placeholder for Neon. JSON file when a path is given
// (GOAT_LOCAL_DB), in memory otherwise. Same tables the Neon schema has:
// users, subscriptions (entitlements), audit_log, plus sessions/checkouts.
export function createLocalDb({ path = null } = {}) {
  let data = emptyDb();
  if (path && existsSync(path)) {
    try { data = { ...emptyDb(), ...JSON.parse(readFileSync(path, 'utf8')) }; } catch { data = emptyDb(); }
  }
  const save = () => {
    if (!path) return;
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(`${path}.tmp`, JSON.stringify(data, null, 2));
    renameSync(`${path}.tmp`, path);
  };
  return {
    get data() { return data; },
    mode: path ? 'local-file' : 'local-memory',
    save,
    audit(action, detail = {}, nowMs = Date.now()) {
      data.audit.push({ id: data.audit.length + 1, action, detail, at: new Date(nowMs).toISOString() });
      save();
    },
    counts() {
      return { users: data.users.length, sessions: data.sessions.length, checkouts: data.checkouts.length, entitlements: data.entitlements.length, audit: data.audit.length };
    },
  };
}

const hashToken = (t) => createHash('sha256').update(t).digest('hex');
const hashPassword = (password, salt = randomBytes(16).toString('hex')) =>
  ({ salt, hash: scryptSync(password, salt, 64).toString('hex') });
function passwordMatches(password, stored) {
  const candidate = Buffer.from(scryptSync(password, stored.salt, 64).toString('hex'));
  const expected = Buffer.from(stored.hash);
  return candidate.length === expected.length && timingSafeEqual(candidate, expected);
}
const publicUser = (u) => ({ id: u.id, email: u.email, createdAt: u.createdAt, ageDeclared18: true });

// Local auth placeholder for Clerk. Passwords are scrypt-hashed, session
// tokens are stored hashed, 18+ declaration is required, fail closed.
export function createLocalAuth({ db, now = () => Date.now(), sessionTtlMs = 7 * 24 * 3600e3 } = {}) {
  const issue = (user) => {
    const token = randomBytes(32).toString('hex');
    const t = now();
    db.data.sessions.push({ tokenHash: hashToken(token), userId: user.id, issuedAt: t, expiresAt: t + sessionTtlMs });
    db.save();
    return token;
  };
  return {
    register({ email, password, ageDeclared18 } = {}) {
      if (ageDeclared18 !== true) return { ok: false, reason: 'age_declaration_required' };
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email || '')) return { ok: false, reason: 'invalid_email' };
      if (!password || password.length < 8) return { ok: false, reason: 'password_too_short' };
      const normalised = email.toLowerCase();
      if (db.data.users.some((u) => u.email === normalised)) return { ok: false, reason: 'email_taken' };
      const user = { id: `usr_${randomBytes(8).toString('hex')}`, email: normalised, password: hashPassword(password), createdAt: new Date(now()).toISOString(), paused: false, excluded: false };
      db.data.users.push(user);
      db.audit('auth.register', { userId: user.id }, now());
      return { ok: true, user: publicUser(user), token: issue(user) };
    },
    login({ email, password } = {}) {
      const user = db.data.users.find((u) => u.email === (email || '').toLowerCase());
      if (!user || !password || !passwordMatches(password, user.password)) return { ok: false, reason: 'invalid_credentials' };
      if (user.paused || user.excluded) return { ok: false, reason: 'account_paused_or_excluded' };
      db.audit('auth.login', { userId: user.id }, now());
      return { ok: true, user: publicUser(user), token: issue(user) };
    },
    verify(token) {
      if (!token) return null;
      const s = db.data.sessions.find((x) => x.tokenHash === hashToken(token));
      if (!s || now() >= s.expiresAt) return null;
      const user = db.data.users.find((u) => u.id === s.userId);
      if (!user || user.paused || user.excluded) return null;
      return publicUser(user);
    },
    logout(token) {
      const before = db.data.sessions.length;
      db.data.sessions = db.data.sessions.filter((x) => x.tokenHash !== hashToken(token || ''));
      db.save();
      return { ok: db.data.sessions.length < before };
    },
  };
}

// Local payments placeholder for Paystack (card, bank, naira) and Bachs
// (stablecoin). Hosted checkout shape, webhook-only entitlement: a client
// return grants nothing. Webhooks are HMAC-signed; locally the secret is a
// placeholder, at deploy it is PAYSTACK_SECRET_KEY / BACHS_WEBHOOK_SECRET.
export function createLocalPayments({ db, prices, now = () => Date.now(), webhookSecret = process.env.GOAT_LOCAL_WEBHOOK_SECRET || 'local-placeholder-webhook-secret' } = {}) {
  const sign = (rawBody) => createHmac('sha512', webhookSecret).update(rawBody).digest('hex');
  return {
    sign,
    startCheckout({ userId, tier, days, provider = 'paystack' } = {}) {
      if (!userId) return { ok: false, reason: 'auth_required' };
      if (!['paystack', 'bachs'].includes(provider)) return { ok: false, reason: 'unknown_provider' };
      const plan = (prices[tier] || []).find((p) => p.days === days && p.naira > 0);
      if (!plan) return { ok: false, reason: 'plan_not_found' };
      if (tier === 'jjc' && provider !== 'paystack') return { ok: false, reason: 'jjc_local_rails_only' };
      const t = now();
      if (tier === 'jjc' && db.data.checkouts.some((c) => c.userId === userId && c.tier === 'jjc' && t - c.createdAt < 7 * 24 * 3600e3)) {
        return { ok: false, reason: 'jjc_once_per_7_days' };
      }
      const checkout = {
        reference: `local_${provider}_${randomBytes(8).toString('hex')}`,
        userId, tier, days, provider, amountMinor: plan.naira * 100, currency: 'NGN',
        status: 'pending', createdAt: t,
      };
      db.data.checkouts.push(checkout);
      db.audit('payments.checkout_started', { reference: checkout.reference, tier, provider }, t);
      return { ok: true, checkout, hostedCheckoutUrl: `/pay/placeholder?reference=${checkout.reference}`, entitlementGranted: false, note: 'Local placeholder checkout. No money moves. Entitlement comes from the signed webhook only.' };
    },
    confirmFromClient() { return { ok: false, reason: 'webhook_only', entitlementGranted: false }; },
    handleWebhook(rawBody, signature) {
      const expected = Buffer.from(sign(rawBody));
      const given = Buffer.from(signature || '');
      if (given.length !== expected.length || !timingSafeEqual(given, expected)) return { ok: false, reason: 'bad_signature', entitlementGranted: false };
      let event;
      try { event = JSON.parse(rawBody); } catch { return { ok: false, reason: 'invalid_json', entitlementGranted: false }; }
      if (!event.id) return { ok: false, reason: 'missing_event_id', entitlementGranted: false };
      if (db.data.webhookEvents.includes(event.id)) return { ok: true, deduped: true, entitlementGranted: false };
      const checkout = db.data.checkouts.find((c) => c.reference === event.reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
      if (event.type !== 'charge.success' || event.status !== 'success') {
        db.data.webhookEvents.push(event.id); checkout.status = 'failed'; db.save();
        return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
      }
      if (event.amountMinor !== checkout.amountMinor || (event.currency || 'NGN') !== checkout.currency) {
        return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      }
      const t = Number.isFinite(event.occurredAt) ? event.occurredAt : now();
      db.data.webhookEvents.push(event.id);
      checkout.status = 'paid';
      const entitlement = { userId: checkout.userId, tier: checkout.tier, reference: checkout.reference, provider: checkout.provider, grantedAt: t, expiresAt: t + checkout.days * 24 * 3600e3, source: 'webhook' };
      db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== checkout.userId);
      db.data.entitlements.push(entitlement);
      db.audit('payments.entitlement_granted', { userId: checkout.userId, tier: checkout.tier }, t);
      return { ok: true, entitlementGranted: true, entitlement };
    },
    // Local only: stands in for the provider calling the webhook after a
    // hosted checkout. Clearly labelled, grants through the webhook path.
    simulateProviderSuccess(reference) {
      const checkout = db.data.checkouts.find((c) => c.reference === reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference' };
      const raw = JSON.stringify({ id: `evt_${randomBytes(6).toString('hex')}`, type: 'charge.success', status: 'success', reference, amountMinor: checkout.amountMinor, currency: checkout.currency, occurredAt: now() });
      return this.handleWebhook(raw, sign(raw));
    },
    entitlementFor(userId) {
      const e = db.data.entitlements.find((x) => x.userId === userId);
      return e && now() < e.expiresAt ? e : null;
    },
  };
}
