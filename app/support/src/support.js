// GOAT AI support-system local stub (Phase 1 foundations, P1-33 structure).
// Instant acknowledgement for all tiers; response windows per Peter's
// 13 Dec 2026 decision: Odogwu instant, Obong Owo within 4 hours,
// JJC within 24 hours. Drafting assistant drafts, owner approves/sends;
// legal mailbox is owner-only. NO live sending in this stub: outbound
// items are queued-not-sent until mailboxes/channels exist (domain-gated).

export const TIER_WINDOWS = Object.freeze({
  odogwu: Object.freeze({ windowMs: 0, instant: true, priority: 0, label: 'instantly' }),
  'obong-owo': Object.freeze({ windowMs: 4 * 3600e3, instant: false, priority: 1, label: 'within 4 hours' }),
  jjc: Object.freeze({ windowMs: 24 * 3600e3, instant: false, priority: 2, label: 'within 24 hours' }),
  'free-trial': Object.freeze({ windowMs: 24 * 3600e3, instant: false, priority: 3, label: 'within 24 hours' }),
});

const MAX_BODY = 20000;
const MAILBOXES = new Set(['support', 'privacy', 'legal']);

export function acknowledgementFor(tier, mailbox = 'support') {
  if (typeof tier !== 'string' || !Object.hasOwn(TIER_WINDOWS, tier)) {
    throw new Error(`unknown tier: ${tier}`);
  }
  const w = TIER_WINDOWS[tier];
  if (mailbox === 'legal') {
    return Object.freeze({
      instant: true,
      message: 'Thanks — your message has been received and routed for owner handling. This acknowledgement confirms receipt only.',
    });
  }
  // Fixed template; ticket content is never interpolated (injection containment).
  return Object.freeze({
    instant: true,
    message: `Thanks — your message has been received. Our support team aims to respond ${w.label}. This acknowledgement confirms receipt only.`,
  });
}

export class SupportQueue {
  #tickets = new Map();
  #audit = [];
  #seq = 0;
  #now;

  constructor({ now = () => Date.now() } = {}) {
    this.#now = now;
  }

  #log(event, ticketId) {
    // Audit carries ids/events only, never ticket body content.
    this.#audit.push(Object.freeze({ event, ticketId, at: this.#now() }));
  }

  submit({ tier, channel = 'email', mailbox = 'support', subject = '', body, contactRef } = {}) {
    if (typeof tier !== 'string' || !Object.hasOwn(TIER_WINDOWS, tier)) {
      throw new Error(`unknown tier: ${tier}`);
    }
    const w = TIER_WINDOWS[tier];
    if (!MAILBOXES.has(mailbox)) throw new Error(`unknown mailbox: ${mailbox}`);
    if (typeof body !== 'string' || body.trim() === '' || body.length > MAX_BODY) {
      throw new Error(`body required, max ${MAX_BODY} chars`);
    }
    if (typeof contactRef !== 'string' || contactRef.trim() === '') {
      throw new Error('contactRef required');
    }
    const createdAt = this.#now();
    const ticket = {
      id: `sup-${++this.#seq}`, seq: this.#seq,
      tier, channel, mailbox,
      subject: String(subject).slice(0, 200),
      body, contactRef,
      ownerOnly: mailbox === 'legal',
      status: 'awaiting-draft',
      createdAt,
      dueAt: createdAt + w.windowMs,
      acknowledgement: acknowledgementFor(tier, mailbox),
      draft: null, rejectionNote: null,
    };
    this.#tickets.set(ticket.id, ticket);
    this.#log('submitted', ticket.id);
    this.#log('acknowledged', ticket.id);
    return { ...ticket };
  }

  get(id) {
    return { ...this.#mustGet(id) };
  }

  #mustGet(id) {
    const t = this.#tickets.get(id);
    if (!t) throw new Error(`unknown ticket: ${id}`);
    return t;
  }

  pending() {
    return [...this.#tickets.values()]
      // Drafter queue: legal (owner-only) never exposed; approved stays
      // pending until owner queues it.
      .filter((t) => !t.ownerOnly &&
        ['awaiting-draft', 'awaiting-approval', 'approved'].includes(t.status))
      .sort((a, b) =>
        TIER_WINDOWS[a.tier].priority - TIER_WINDOWS[b.tier].priority ||
        a.createdAt - b.createdAt || a.seq - b.seq)
      .map((t) => ({ ...t }));
  }

  draft(id, text, { role } = {}) {
    const t = this.#mustGet(id);
    if (t.ownerOnly) throw new Error('legal mailbox is owner-only: drafting disabled');
    if (role !== 'drafter') throw new Error('only the drafter role may draft');
    if (t.status !== 'awaiting-draft') throw new Error(`cannot draft while status is ${t.status}`);
    if (typeof text !== 'string' || text.trim() === '') throw new Error('draft text required');
    t.draft = text;
    t.status = 'awaiting-approval';
    this.#log('drafted', id);
    return { ...t };
  }

  approve(id, { role } = {}) {
    const t = this.#mustGet(id);
    if (role !== 'owner') throw new Error('only the owner may approve/send');
    if (t.status !== 'awaiting-approval' || !t.draft) throw new Error('no draft awaiting approval');
    t.status = 'approved';
    this.#log('approved', id);
    return { ...t };
  }

  reject(id, { role, note = '' } = {}) {
    const t = this.#mustGet(id);
    if (role !== 'owner') throw new Error('only the owner may reject');
    if (t.status !== 'awaiting-approval') throw new Error('no draft awaiting approval');
    t.status = 'awaiting-draft';
    t.draft = null;
    t.rejectionNote = note;
    this.#log('rejected', id);
    return { ...t };
  }

  queueOutbound(id, { role } = {}) {
    const t = this.#mustGet(id);
    if (t.status !== 'approved') throw new Error('outbound requires owner approval first');
    if (role !== 'owner') throw new Error('only the owner may send');
    // Local stub: never sends. Live channels arrive with domain/mailboxes.
    t.status = 'queued-not-sent';
    this.#log('queued-not-sent', id);
    return Object.freeze({ ticketId: id, sent: false, reason: 'live sending disabled in local stub' });
  }

  breached(at = this.#now()) {
    // Nothing is ever sent by this stub, so approved/queued-not-sent past
    // due still breach. Owner SLA view: includes legal tickets.
    return [...this.#tickets.values()]
      .filter((t) => at > t.dueAt)
      .sort((a, b) =>
        TIER_WINDOWS[a.tier].priority - TIER_WINDOWS[b.tier].priority ||
        a.createdAt - b.createdAt || a.seq - b.seq)
      .map((t) => ({ ...t }));
  }

  auditLog() {
    return [...this.#audit];
  }
}
