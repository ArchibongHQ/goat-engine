// B53 lifecycle alerts: the call site that wires Q32 reminders
// (expiry minus 24h, at expiry, win-back day 7) to a signed-in
// account, with Q86 push kept honest. Consent is explicit and
// per account. Expiry comes from server state only (pass first,
// then trial); a client cannot set it. Delivery is a mock outbox
// in memory: no email, WhatsApp, Telegram or push message leaves
// this process. Live sending stays gated on deploy, and for push
// on an HTTPS origin plus VAPID keys through Secure Vault.
// shortcut: in-memory per account, lost on restart. Upgrade path
// is the Neon persistence slice at deploy.
import { createLifecycleReminders } from '../trial-lifecycle/src/index.mjs';

const CHANNELS = ['email', 'whatsapp', 'push', 'telegram'];

export function createLifecycleAlerts({ now = () => Date.now(), expiryFor, pushConfig } = {}) {
  if (typeof expiryFor !== 'function') throw new Error('expiryFor interface required');
  const accounts = new Map(); // userId -> { svc, outbox, consent }
  const account = (userId) => {
    if (!accounts.has(userId)) {
      const outbox = [];
      accounts.set(userId, { svc: createLifecycleReminders({ outbox }), outbox, consent: null });
    }
    return accounts.get(userId);
  };
  const gate = () => {
    const push = typeof pushConfig === 'function'
      ? pushConfig()
      : { configured: false, gated: 'Web push sending is gated on deploy: HTTPS origin plus VAPID keys through Secure Vault.' };
    return {
      delivery: 'mock-outbox-only',
      liveSending: 'gated on deploy: no lifecycle message is sent from here yet',
      push: { configured: Boolean(push.configured), gated: push.gated ?? null },
    };
  };

  return {
    consent(userId, { channel, consent, consentExpiresAt } = {}) {
      if (!CHANNELS.includes(channel)) return { status: 'unknown-channel', reminders: [], channels: CHANNELS };
      const a = account(userId);
      const expiresAt = expiryFor(userId);
      if (!expiresAt) return { status: 'no-expiry-known', reminders: [], ...gate() };
      const r = a.svc.schedule({
        userId, expiresAt, channel, consent, consentExpiresAt, now: new Date(now()),
      });
      if (r.status === 'scheduled') {
        a.consent = { channel, grantedAt: new Date(now()).toISOString(),
          ...(consentExpiresAt ? { expiresAt: consentExpiresAt } : {}) };
      }
      return { ...r, ...gate() };
    },
    unsubscribe(userId) {
      const a = account(userId);
      a.svc.unsubscribe(userId);
      a.consent = null;
      // Fresh reminder set, so a later explicit consent can schedule
      // again. The mock outbox history stays for the account record.
      a.svc = createLifecycleReminders({ outbox: a.outbox });
      return { status: 'unsubscribed', ...gate() };
    },
    status(userId) {
      const a = account(userId);
      // Mock dispatch on read: due reminders land in the own outbox
      // once. Nothing is sent anywhere; see gate().
      a.svc.dispatchDue(new Date(now()));
      return {
        consent: a.consent,
        channels: CHANNELS,
        pending: a.svc.pending()
          .filter((r) => r.userId === userId)
          .map(({ id, state, ...r }) => r),
        outbox: a.outbox.filter((m) => m.userId === userId),
        ...gate(),
      };
    },
  };
}
