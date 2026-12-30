// GOAT AI support-system local stub (Phase 1 foundations, P1-33 structure).
// Instant acknowledgement for all tiers; response windows per Peter's
// 13 Dec 2026 decision: Odogwu instant, Obong Owo within 4 hours,
// JJC and Free Trial have no support (website benefits govern, Peter 30 Dec 2026). Drafting assistant drafts, owner approves/sends;
// legal mailbox is owner-only. NO live sending in this stub: outbound
// items are queued-not-sent until mailboxes/channels exist (domain-gated).

export const TIER_WINDOWS = Object.freeze({
  odogwu: Object.freeze({ windowMs: 0, instant: true, priority: 0, label: 'instantly' }),
  'obong-owo': Object.freeze({ windowMs: 4 * 3600e3, instant: false, priority: 1, label: 'within 4 hours' }),
  jjc: Object.freeze({ windowMs: null, instant: false, priority: 2, label: 'no support on this tier' }),
  'free-trial': Object.freeze({ windowMs: null, instant: false, priority: 3, label: 'no support on this tier' }),
});

const MAX_BODY = 20000;
const MAILBOXES = new Set(['support', 'privacy', 'legal']);

// Reply clock working window: Monday to Friday, 09:00 to 17:00 in
// Africa/Lagos. Decision 47 promises a reply within 4 working hours
// (top tier instant) but does not name the hours, so the window is
// stated here in one place and every measurement uses it. Lagos time
// is UTC+1 all year, with no daylight saving shift.
export const WORKING_WINDOW = Object.freeze({
  timeZone: 'Africa/Lagos', startHour: 9, endHour: 17, utcOffsetMs: 3600e3,
});

// Milliseconds between two timestamps that fall inside the working
// window. Nights and weekends count as zero. Returns 0 when the end
// is not after the start.
export function workingHoursElapsedMs(startMs, endMs) {
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) return 0;
  const off = WORKING_WINDOW.utcOffsetMs;
  let total = 0;
  // Walk Lagos calendar days, held as UTC dates shifted by the offset.
  let day = Math.floor((startMs + off) / 86400e3) * 86400e3;
  const lastDay = Math.floor((endMs + off) / 86400e3) * 86400e3;
  for (; day <= lastDay; day += 86400e3) {
    const weekday = new Date(day).getUTCDay();
    if (weekday === 0 || weekday === 6) continue;
    const open = day + WORKING_WINDOW.startHour * 3600e3 - off;
    const close = day + WORKING_WINDOW.endHour * 3600e3 - off;
    total += Math.max(0, Math.min(endMs, close) - Math.max(startMs, open));
  }
  return total;
}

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
    message: w.windowMs === null ? 'Thanks — your message has been received. This tier has no support window. This acknowledgement confirms receipt only.' : `Thanks — your message has been received. Our support team aims to respond ${w.label}. This acknowledgement confirms receipt only.`,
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

  submit({ tier, channel = 'email', mailbox = 'support', subject = '', body, contactRef, createdAt: suppliedCreatedAt } = {}) {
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
    if (suppliedCreatedAt !== undefined && !Number.isFinite(suppliedCreatedAt)) {
      throw new Error('createdAt must be a timestamp');
    }
    const createdAt = suppliedCreatedAt ?? this.#now();
    const ticket = {
      id: `sup-${++this.#seq}`, seq: this.#seq,
      tier, channel, mailbox,
      subject: String(subject).slice(0, 200),
      body, contactRef,
      ownerOnly: mailbox === 'legal',
      status: 'awaiting-draft',
      createdAt,
      dueAt: w.windowMs === null ? null : createdAt + w.windowMs,
      acknowledgement: acknowledgementFor(tier, mailbox),
      draft: null, rejectionNote: null, firstReplyAt: null,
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

  // Record when staff first replied. The caller supplies the time;
  // this records a fact, it does not send anything. Recorded once:
  // a later reply never moves the first reply time.
  recordFirstReply(id, { at = this.#now(), role } = {}) {
    const t = this.#mustGet(id);
    if (role !== 'owner' && role !== 'drafter') {
      throw new Error('only a staff role may record a first reply');
    }
    if (!Number.isFinite(at)) throw new Error('first reply time must be a timestamp');
    if (at < t.createdAt) throw new Error('first reply cannot be before the thread was created');
    if (t.firstReplyAt !== null) throw new Error('first reply already recorded');
    t.firstReplyAt = at;
    this.#log('first-reply', id);
    return { ...t };
  }

  // Reply clock for one thread. An unanswered thread reads as waiting
  // or breached with its working-hours age, never as answered.
  replyClock(id, at = this.#now()) {
    const t = this.#mustGet(id);
    const windowMs = TIER_WINDOWS[t.tier].windowMs;
    const measuredTo = t.firstReplyAt ?? at;
    const workingElapsedMs = workingHoursElapsedMs(t.createdAt, measuredTo);
    const inside = windowMs === null ? null : workingElapsedMs <= windowMs;
    const status = windowMs === null ? 'no-support-tier' : t.firstReplyAt !== null
      ? (inside ? 'answered-inside-window' : 'answered-breached')
      : (inside ? 'waiting' : 'breached');
    return Object.freeze({
      ticketId: t.id, tier: t.tier, status,
      createdAt: t.createdAt, firstReplyAt: t.firstReplyAt,
      workingElapsedMs, windowMs,
    });
  }

  // Unanswered threads only, top tier first, then oldest first, each
  // with its reply clock flag so staffing can be measured.
  replyQueue(at = this.#now()) {
    return [...this.#tickets.values()]
      .filter((t) => t.firstReplyAt === null && (TIER_WINDOWS[t.tier].windowMs !== null || t.ownerOnly)) // rule-map: D35 effect=quota
      .sort((a, b) =>
        TIER_WINDOWS[a.tier].priority - TIER_WINDOWS[b.tier].priority ||
        a.createdAt - b.createdAt || a.seq - b.seq)
      .map((t) => this.replyClock(t.id, at));
  }

  breached(at = this.#now()) {
    // Nothing is ever sent by this stub, so approved/queued-not-sent past
    // due still breach. A recorded first reply takes the thread off this
    // list; replyClock keeps whether that reply was inside the window.
    // Owner SLA view: includes legal tickets.
    return [...this.#tickets.values()]
      .filter((t) => t.firstReplyAt === null && t.dueAt !== null && at > t.dueAt) // rule-map: D35 effect=quota
      .sort((a, b) =>
        TIER_WINDOWS[a.tier].priority - TIER_WINDOWS[b.tier].priority ||
        a.createdAt - b.createdAt || a.seq - b.seq)
      .map((t) => ({ ...t }));
  }

  auditLog() {
    return [...this.#audit];
  }
}
