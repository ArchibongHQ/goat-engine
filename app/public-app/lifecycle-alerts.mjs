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
import { JobQueue } from '../qqueue/infra-obs/src/queue.mjs';

// Q68 first real caller: each scheduled reminder is one queued job
// (normal lane, idempotency key per reminder and consent generation),
// and due dispatch drains the queue instead of running inline on read.
// A failed dispatch retries with backoff and dead-letters visibly in
// status().queue. In-memory contract only: Postgres backing, a
// deployed worker and an admin dead-letter view are the DONE gate.
const REMINDER_JOB = 'lifecycle.reminder-dispatch';

const CHANNELS = ['email', 'whatsapp', 'push', 'telegram'];

export function createLifecycleAlerts({ now = () => Date.now(), expiryFor, pushConfig, sendReminder = null } = {}) {
  if (sendReminder !== null && typeof sendReminder !== 'function') {
    throw new Error('sendReminder must be a function');
  }
  if (typeof expiryFor !== 'function') throw new Error('expiryFor interface required');
  const accounts = new Map(); // userId -> { svc, outbox, consent, generation }
  const queue = new JobQueue({ now });
  const queueView = () => ({ ...queue.stats(), deadLetters: queue.deadLetters().length });
  const account = (userId) => {
    if (!accounts.has(userId)) {
      const outbox = [];
      accounts.set(userId, { svc: createLifecycleReminders({ outbox }), outbox, consent: null, generation: 0 });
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

  // Bounded drain. Each claimed job dispatches only its own named
  // reminder, so a failing or dead-lettered reminder is never sent
  // by a sibling job. A failure backs off alone; siblings continue.
  const drainJobs = (filter, maxJobs = 100) => {
    let processed = 0;
    let job;
    while (processed < maxJobs && (job = queue.claim(filter))) {
      processed += 1;
      try {
        const owner = accounts.get(job.payload.userId);
        if (owner) {
          // Consent fence: a job left queued by unsubscribe names a
          // reminder that is no longer pending, so it must not reach
          // the send hook either. Check pending before sending; a
          // send failure leaves the reminder pending for its retry.
          const live = owner.svc.pending().some((r) => r.userId === job.payload.userId
            && r.kind === job.payload.kind && r.channel === job.payload.channel
            && r.scheduledFor === job.payload.scheduledFor);
          if (live) {
            if (sendReminder) sendReminder(job.payload);
            owner.svc.dispatchOne(job.payload, new Date(now()));
          }
        }
        queue.complete(job.id);
      } catch (err) {
        queue.fail(job.id, err);
      }
    }
    return processed;
  };

  return {
    // Explicit worker operation: drain due jobs across accounts,
    // bounded. A status read never does this as a side effect.
    drainDue(maxJobs = 100) {
      if (!Number.isInteger(maxJobs) || maxJobs < 1) {
        throw new Error('maxJobs must be a positive integer');
      }
      return { processed: drainJobs(null, maxJobs), queue: queueView() };
    },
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
        for (const rem of a.svc.pending().filter((x) => x.userId === userId)) {
          // Payload carries opaque ids and timing only, never a
          // contact address. Duplicate consent dedupes on the key.
          queue.enqueue(REMINDER_JOB,
            { userId, kind: rem.kind, channel: rem.channel, scheduledFor: rem.scheduledFor },
            { lane: 'normal', runAt: new Date(rem.scheduledFor).getTime(),
              idempotencyKey: `${rem.id}:g${a.generation}` });
        }
      }
      return { ...r, queue: queueView(), ...gate() };
    },
    unsubscribe(userId) {
      const a = account(userId);
      a.svc.unsubscribe(userId);
      a.consent = null;
      // Fresh reminder set, so a later explicit consent can schedule
      // again. The mock outbox history stays for the account record.
      a.svc = createLifecycleReminders({ outbox: a.outbox });
      a.generation += 1; // fresh keys, so re-consent queues new jobs
      return { status: 'unsubscribed', queue: queueView(), ...gate() };
    },
    status(userId) {
      const a = account(userId);
      // Mock dispatch on read, through the Q68 queue: due reminder
      // jobs claim in lane order and land in the own outbox once.
      // Nothing is sent anywhere; see gate(). A job whose reminder
      // was cancelled by unsubscribe dispatches nothing.
      // Own account only, bounded: another account reading status
      // must never drain this account's reminder jobs.
      drainJobs((job) => job.payload.userId === userId);
      return {
        consent: a.consent,
        channels: CHANNELS,
        pending: a.svc.pending()
          .filter((r) => r.userId === userId)
          .map(({ id, state, ...r }) => r),
        outbox: a.outbox.filter((m) => m.userId === userId),
        queue: queueView(),
        ...gate(),
      };
    },
  };
}
