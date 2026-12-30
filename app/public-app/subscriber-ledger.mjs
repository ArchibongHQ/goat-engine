// Subscriber ledger and support thread (PRD CP-12, CP-18), local
// beta. The bankroll ledger records a code the user says they
// placed, the stake and odds they state, and the result they
// report. It never holds money, places a bet or settles anything
// itself. Support reports persist as one thread per reference so
// the user can add to the same thread and close it. Staff replies
// land in this same thread: the admin queue reads and writes this
// same store file, and support reads reload it first.
import { randomBytes } from 'node:crypto';
import { ledgerGuardrails } from './guardrail-tools.mjs';
import { parseStrictTimestampMs } from './strict-timestamp.mjs';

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


// BG-04 personal records view. Reads the subscriber own settled
// ledger entries only, for a chosen period on settled time. Profit
// and return on stakes reuse the bankroll summary maths. Best and
// worst markets come from the optional market recorded on each
// entry, and closing line value from the optional closing odds:
// taken odds divided by closing odds minus 1, averaged over the
// entries that carry closing odds, with the count shown so a thin
// sample is not dressed up. An empty period says so plainly. No
// win is invented and no entry from another account can enter,
// because the caller passes only own entries.
export function personalRecords(entries, { from = null, to = null } = {}) {
  const parseDay = (v, end) => {
    if (v === null || v === undefined || v === '') return null;
    if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return NaN;
    const ms = Date.parse(`${v}T00:00:00.000Z`);
    // Lane789: shape plus Date.parse is not a calendar check,
    // because Date.parse rolls overflow days forward instead of
    // refusing, so from 2026-02-30 silently read from 2 March.
    // Round-trip: the parsed instant formatted back to an ISO date
    // must equal the input string exactly, else invalid_period.
    if (!Number.isFinite(ms)
        || new Date(ms).toISOString().slice(0, 10) !== v) return NaN;
    return ms + (end ? 24 * 60 * 60 * 1000 - 1 : 0);
  };
  const fromMs = parseDay(from, false);
  const toMs = parseDay(to, true);
  if (Number.isNaN(fromMs) || Number.isNaN(toMs)
      || (fromMs !== null && toMs !== null && fromMs > toMs)) {
    return { ok: false, reason: 'invalid_period' };
  }
  const settled = (Array.isArray(entries) ? entries : []).filter((e) => {
    if (!e || e.status === 'open' || !e.settledAt) return false;
    const at = parseStrictTimestampMs(e.settledAt);
    if (!Number.isFinite(at)) return false;
    return (fromMs === null || at >= fromMs) && (toMs === null || at <= toMs);
  });
  const summary = bankrollSummary(settled);
  const byMarket = new Map();
  let entriesWithoutMarket = 0;
  for (const e of settled) {
    const market = typeof e.market === 'string' && e.market.trim()
      ? e.market.trim() : null;
    if (!market) { entriesWithoutMarket += 1; continue; }
    const row = byMarket.get(market) || { market, settled: 0,
      stakedNaira: 0, returnedNaira: 0 };
    row.settled += 1;
    row.stakedNaira += e.stakeNaira || 0;
    row.returnedNaira += e.returnedNaira || 0;
    byMarket.set(market, row);
  }
  const markets = [...byMarket.values()].map((row) => ({
    market: row.market, settled: row.settled,
    stakedNaira: round2(row.stakedNaira),
    returnedNaira: round2(row.returnedNaira),
    profitNaira: round2(row.returnedNaira - row.stakedNaira),
    roiPct: row.stakedNaira > 0
      ? round2(((row.returnedNaira - row.stakedNaira) / row.stakedNaira) * 100)
      : null,
  })).sort((a, b) => b.profitNaira - a.profitNaira
    || a.market.localeCompare(b.market));
  const clv = settled.filter((e) => typeof e.closingOdds === 'number'
    && e.closingOdds > 1 && typeof e.combinedOdds === 'number')
    .map((e) => (e.combinedOdds / e.closingOdds - 1) * 100);
  const empty = settled.length === 0;
  const lines = empty
    ? ['No settled bets in this period yet. Log a placed code and '
      + 'settle it, and your records will build from your own history. '
      + 'Nothing is shown until then.']
    : [`${settled.length} settled bet${settled.length === 1 ? '' : 's'} `
      + `in this period. Profit ${summary.profitNaira} naira on `
      + `${summary.stakedNaira} naira staked`
      + (summary.roiPct === null ? '.'
        : `, return on stakes ${summary.roiPct} percent.`),
      ...(markets.length ? [`Best market: ${markets[0].market} `
        + `(${markets[0].profitNaira} naira over ${markets[0].settled}).`,
        `Worst market: ${markets[markets.length - 1].market} `
        + `(${markets[markets.length - 1].profitNaira} naira over `
        + `${markets[markets.length - 1].settled}).`] : []),
      clv.length ? `Closing line value averages `
        + `${round2(clv.reduce((a, b) => a + b, 0) / clv.length)} percent `
        + `over ${clv.length} entr${clv.length === 1 ? 'y' : 'ies'} `
        + 'with closing odds recorded.'
        : 'Closing line value is not shown: no entry in this period '
          + 'carries closing odds.'];
  return { ok: true, empty,
    period: { from: from || null, to: to || null },
    sampleSize: settled.length, settled: summary.settled,
    won: summary.won, lost: summary.lost, void: summary.void,
    stakedNaira: summary.stakedNaira, returnedNaira: summary.returnedNaira,
    profitNaira: summary.profitNaira, roiPct: summary.roiPct,
    winRatePct: summary.winRatePct, markets,
    bestMarket: markets.length ? markets[0] : null,
    worstMarket: markets.length ? markets[markets.length - 1] : null,
    entriesWithoutMarket,
    closingLine: { count: clv.length,
      avgClvPct: clv.length
        ? round2(clv.reduce((a, b) => a + b, 0) / clv.length) : null },
    lines,
    note: 'Self-reported: your own settled history only, from codes, '
      + 'stakes and results you reported yourself. Not verified '
      + 'results. This view never holds money and never places a '
      + 'bet. 18+ only.' };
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
    personalRecords(userId, query = {}) {
      return personalRecords(entriesFor(userId).map(view), query);
    },
    // BG-01 and BG-06 signed-in check. Own entries and own saved
    // limits only, picked by the session user id. The caller may
    // send a planned stake and nothing about the past.
    guardrails(userId, body = {}, settingsOverride = undefined) {
      const user = (db.data.users || []).find((u) => u.id === userId);
      return ledgerGuardrails({ entries: entriesFor(userId).map(view),
        settings: settingsOverride ?? ((user && user.settings) || {}),
        plannedStakeNaira: body.plannedStakeNaira, nowMs: now() });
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
      const market = body.market === undefined || body.market === null
        ? null : typeof body.market === 'string' ? body.market.trim() : '';
      if (market !== null && (!market || market.length > 60))
        return { ok: false, reason: 'invalid_market' };
      const closingOdds = body.closingOdds === undefined
        || body.closingOdds === null ? null : Number(body.closingOdds);
      if (closingOdds !== null && (!Number.isFinite(closingOdds)
          || closingOdds <= 1 || closingOdds > 10000))
        return { ok: false, reason: 'invalid_closing_odds' };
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
        market, closingOdds,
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
      let closingOdds = entry.closingOdds ?? null;
      if (body.closingOdds !== undefined && body.closingOdds !== null) {
        closingOdds = Number(body.closingOdds);
        if (!Number.isFinite(closingOdds) || closingOdds <= 1
            || closingOdds > 10000)
          return { ok: false, reason: 'invalid_closing_odds' };
      }
      if (body.returnedNaira !== undefined) {
        returned = Number(body.returnedNaira);
        if (!Number.isFinite(returned) || returned < 0 || returned > entry.potentialReturnNaira)
          return { ok: false, reason: 'invalid_returned' };
      }
      entry.closingOdds = closingOdds;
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
