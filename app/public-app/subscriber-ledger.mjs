// Subscriber ledger and support thread (PRD CP-12, CP-18), local
// beta. The bankroll ledger records a code the user says they
// placed, the stake and odds they state, and the result they
// report. It never holds money, places a bet or settles anything
// itself. Support reports persist as one thread per reference so
// the user can add to the same thread and close it. Staff replies
// land in this same thread: the admin queue reads and writes this
// same store file, and support reads reload it first.
import { randomBytes } from 'node:crypto';

const round2 = (n) => Math.round(n * 100) / 100;
const RESULTS = ['won', 'lost', 'void'];
// Bounds (B19): the store is one local file the app reloads, so
// cap what one account can add. A replay of a stored entry is
// not a new slot. An idempotency key past the limit is refused
// whole, never cut down into a different key that could replay
// the wrong entry.
const MAX_ENTRIES_PER_USER = 1000;
// B33: B19 capped messages per thread but not new threads, so
// one account could open threads without limit. Cap open
// threads per user at 10, the same per-user bound as push
// subscriptions and tracking watches. Closed threads free a
// slot. The cancellation thread is exempt from creation
// blocking (hard wall, one reused thread) but counts as open.
export const MAX_OPEN_SUPPORT_THREADS_PER_USER = 10;
const MAX_MESSAGES_PER_THREAD = 200;
const MAX_IDEMPOTENCY_KEY = 80;
const MAX_MESSAGE = 1000;

export function bankrollSummary(entries) {
  const settled = entries.filter((e) => e.status !== 'open');
  const won = settled.filter((e) => e.status === 'won').length;
  const lost = settled.filter((e) => e.status === 'lost').length;
  const staked = settled.reduce((s, e) => s + e.stakeNaira, 0);
  const returned = settled.reduce((s, e) => s + (e.returnedNaira || 0), 0);
  return {
    entries: entries.length,
    open: entries.length - settled.length,
    openStakeNaira: round2(entries.filter((e) => e.status === 'open')
      .reduce((s, e) => s + e.stakeNaira, 0)),
    settled: settled.length, won, lost,
    void: settled.filter((e) => e.status === 'void').length,
    stakedNaira: round2(staked), returnedNaira: round2(returned),
    profitNaira: round2(returned - staked),
    roiPct: staked > 0 ? round2(((returned - staked) / staked) * 100) : null,
    winRatePct: won + lost > 0 ? round2((won / (won + lost)) * 100) : null,
  };
}

export function createSubscriberLedger({ db, now = () => Date.now() }) {
  db.data.bankrollEntries = db.data.bankrollEntries || [];
  db.data.supportThreads = db.data.supportThreads || [];
  const entriesFor = (userId) => db.data.bankrollEntries.filter((e) => e.userId === userId);
  const threadsFor = (userId) => db.data.supportThreads.filter((t) => t.userId === userId);
  const view = (e) => ({ ...e });
  const threadView = (t) => ({ id: t.id, reference: t.reference, tag: t.tag,
    kind: t.kind || null,
    summary: t.summary, status: t.status, createdAt: t.createdAt,
    updatedAt: t.updatedAt, messages: t.messages || [],
    satisfactionQuestion: 'Did this solve your problem? Reply yes or no.' });

  return {
    bankroll(userId) {
      const entries = entriesFor(userId).map(view).reverse();
      return { ok: true, entries, summary: bankrollSummary(entries),
        note: 'Your own record of codes you placed and how they settled. This ledger never holds money and never places a bet. 18+ only.' };
    },
    addBankroll(userId, body = {}) {
      const code = typeof body.code === 'string'
        ? body.code.trim().toUpperCase() : '';
      const bookmaker = typeof body.bookmaker === 'string'
        ? body.bookmaker.trim() : '';
      const stake = Number(body.stakeNaira);
      const odds = Number(body.combinedOdds);
      if (!/^[A-Z0-9-]{3,32}$/.test(code)) return { ok: false, reason: 'invalid_code' };
      if (!bookmaker || bookmaker.length > 40) return { ok: false, reason: 'invalid_bookmaker' };
      if (!Number.isFinite(stake) || round2(stake) <= 0 || stake > 10000000)
        return { ok: false, reason: 'invalid_stake' };
      if (!Number.isFinite(odds) || odds <= 1 || odds > 10000)
        return { ok: false, reason: 'invalid_odds' };
      const key = body.idempotencyKey ?? null;
      if (key !== null && (typeof key !== 'string' || !key
        || key.length > MAX_IDEMPOTENCY_KEY))
        return { ok: false, reason: 'invalid_idempotency_key' };
      if (key) {
        const prior = entriesFor(userId).find((e) => e.idempotencyKey === key);
        if (prior) return { ok: true, entry: view(prior), replay: true };
      }
      if (entriesFor(userId).length >= MAX_ENTRIES_PER_USER)
        return { ok: false, reason: 'too_many_entries' };
      const entry = { id: `bank-${randomBytes(6).toString('hex')}`, userId, code,
        bookmaker, stakeNaira: round2(stake), combinedOdds: odds,
        potentialReturnNaira: round2(stake * odds), status: 'open',
        returnedNaira: null, profitNaira: null, idempotencyKey: key,
        placedAt: new Date(now()).toISOString(), settledAt: null };
      db.data.bankrollEntries.push(entry);
      db.audit('bankroll.added', { userId, entryId: entry.id }, now());
      db.save();
      return { ok: true, entry: view(entry) };
    },
    settleBankroll(userId, body = {}) {
      const entry = entriesFor(userId).find((e) => e.id === String(body.id || ''));
      if (!entry) return { ok: false, reason: 'entry_not_found' };
      if (!RESULTS.includes(body.result)) return { ok: false, reason: 'invalid_result' };
      if (entry.status !== 'open') {
        return entry.status === body.result
          ? { ok: true, entry: view(entry), replay: true }
          : { ok: false, reason: 'already_settled' };
      }
      let returned = body.result === 'won' ? entry.potentialReturnNaira
        : body.result === 'void' ? entry.stakeNaira : 0;
      if (body.returnedNaira !== undefined) {
        returned = Number(body.returnedNaira);
        if (!Number.isFinite(returned) || returned < 0 || returned > entry.potentialReturnNaira)
          return { ok: false, reason: 'invalid_returned' };
      }
      entry.status = body.result;
      entry.returnedNaira = round2(returned);
      entry.profitNaira = round2(returned - entry.stakeNaira);
      entry.settledAt = new Date(now()).toISOString();
      db.audit('bankroll.settled', { userId, entryId: entry.id, result: body.result }, now());
      db.save();
      return { ok: true, entry: view(entry) };
    },
    deleteBankroll(userId, body = {}) {
      const before = db.data.bankrollEntries.length;
      db.data.bankrollEntries = db.data.bankrollEntries
        .filter((e) => !(e.userId === userId && e.id === String(body.id || '')));
      const deleted = db.data.bankrollEntries.length < before;
      if (deleted) { db.audit('bankroll.deleted', { userId }, now()); db.save(); }
      return { ok: deleted, deleted, ...(deleted ? {} : { reason: 'entry_not_found' }) };
    },
    openSupportThread(userId, { tag, summary }) {
      db.reloadCollection?.('supportThreads');
      const openThreads = threadsFor(userId)
        .filter((t) => t.reference && t.status !== 'closed').length;
      if (openThreads >= MAX_OPEN_SUPPORT_THREADS_PER_USER)
        return { ok: false, reason: 'too_many_open_threads',
          limit: MAX_OPEN_SUPPORT_THREADS_PER_USER, openThreads,
          note: 'Close a solved thread, or add to an open one, before opening a new thread.' };
      const at = new Date(now()).toISOString();
      const thread = { id: `support-user-${randomBytes(6).toString('hex')}`,
        reference: `SUP-${randomBytes(3).toString('hex').toUpperCase()}`,
        userId, tag, summary, status: 'pending', createdAt: at, updatedAt: at,
        messages: [{ from: 'user', text: summary, at }] };
      db.data.supportThreads.push(thread);
      db.audit('support.thread_opened', { userId, reference: thread.reference, tag }, now());
      db.save();
      return threadView(thread);
    },
    supportThreads(userId) {
      db.reloadCollection?.('supportThreads');
      return { ok: true, threads: threadsFor(userId)
        .filter((t) => t.reference).map(threadView).reverse(),
        note: 'Support replies land in the same thread, under the same reference.' };
    },
    replySupportThread(userId, body = {}) {
      db.reloadCollection?.('supportThreads');
      const thread = threadsFor(userId)
        .find((t) => t.reference === String(body.reference || '').trim().toUpperCase());
      if (!thread) return { ok: false, reason: 'thread_not_found' };
      const text = typeof body.message === 'string' ? body.message.trim() : '';
      if (!text) return { ok: false, reason: 'message_required' };
      if (text.length > MAX_MESSAGE)
        return { ok: false, reason: 'message_too_long' };
      if ((thread.messages || []).length >= MAX_MESSAGES_PER_THREAD)
        return { ok: false, reason: 'too_many_messages' };
      const at = new Date(now()).toISOString();
      thread.messages = thread.messages || [];
      thread.messages.push({ from: 'user', text, at });
      thread.status = 'pending';
      thread.updatedAt = at;
      db.audit('support.thread_reply', { userId, reference: thread.reference }, now());
      db.save();
      return { ok: true, thread: threadView(thread) };
    },
    satisfySupportThread(userId, body = {}) {
      db.reloadCollection?.('supportThreads');
      const thread = threadsFor(userId)
        .find((t) => t.reference === String(body.reference || '').trim().toUpperCase());
      if (!thread) return { ok: false, reason: 'thread_not_found' };
      if (typeof body.satisfied !== 'boolean') return { ok: false, reason: 'satisfied_required' };
      thread.status = body.satisfied ? 'closed' : 'pending';
      thread.satisfied = body.satisfied;
      thread.updatedAt = new Date(now()).toISOString();
      db.audit('support.thread_satisfaction',
        { userId, reference: thread.reference, satisfied: body.satisfied }, now());
      db.save();
      return { ok: true, thread: threadView(thread) };
    },
  };
}
