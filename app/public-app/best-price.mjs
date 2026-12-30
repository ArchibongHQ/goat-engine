// BG-03 best price before booking. The per book price table is
// built only from bundle or conversion data handed to this tool:
// every price must carry its source and the time it was captured,
// and a price from anywhere else is refused whole. Nothing is
// fetched from a bookmaker and no price is invented, so a book
// with no price in the data is simply absent from the table, and
// a leg with no price at all says so. Prices older than the stale
// window are labelled stale, never quietly presented as current.
// The check sits before booking: it names the best price, the
// book that pays it, and how the break even win rate moves
// against the source book price when one is in the data.

import { parseStrictTimestampMs } from './strict-timestamp.mjs';

export const BEST_PRICE_MAX_LEGS = 50;
export const BEST_PRICE_MAX_BOOKS_PER_LEG = 20;
export const BEST_PRICE_STALE_AFTER_MS = 15 * 60 * 1000;

const LABEL = 'Prices from bundle or conversion data as supplied, '
  + 'not verified here. A book with no price in that data is left '
  + 'out, never estimated. Stale prices are labelled stale. '
  + 'Check the price at the book before you book. Analysis only. '
  + 'Picks can lose. 18+';
const SOURCES = ['bundle', 'conversion'];
const round2 = (n) => Math.round(n * 100) / 100;
const breakEven = (odds) => round2(100 / odds);
const text = (v, max) => typeof v === 'string' && v.trim().length > 0
  && v.trim().length <= max;
const unknown = (obj, fields) => Object.keys(obj)
  .some((k) => !fields.includes(k));

function cleanPrice(price, nowMs) {
  if (!price || typeof price !== 'object' || Array.isArray(price)) {
    return { ok: false, reason: 'price_required' };
  }
  if (unknown(price, ['bookmaker', 'odds', 'source', 'capturedAt'])) {
    return { ok: false, reason: 'unknown_price_fields' };
  }
  if (!text(price.bookmaker, 40)) {
    return { ok: false, reason: 'price_bookmaker_invalid' };
  }
  if (typeof price.odds !== 'number' || !Number.isFinite(price.odds)
      || price.odds <= 1 || price.odds > 1000) {
    return { ok: false, reason: 'price_odds_invalid' };
  }
  if (!SOURCES.includes(price.source)) {
    return { ok: false, reason: 'price_source_invalid' };
  }
  // Lane807: strict parse, an overflow capture day refuses
  // instead of rolling forward into a fresh-looking price.
  const capturedMs = parseStrictTimestampMs(price.capturedAt);
  // A capture time in the future cannot be trusted as fresh.
  if (!Number.isFinite(capturedMs) || capturedMs > nowMs + 5 * 60 * 1000) {
    return { ok: false, reason: 'price_time_invalid' };
  }
  const ageMs = Math.max(0, nowMs - capturedMs);
  return { ok: true, price: {
    bookmaker: price.bookmaker.trim(), odds: price.odds,
    source: price.source,
    capturedAt: new Date(capturedMs).toISOString(),
    ageSeconds: Math.round(ageMs / 1000),
    stale: ageMs > BEST_PRICE_STALE_AFTER_MS,
    breakEvenWinRatePct: breakEven(price.odds),
  } };
}

// Slip on screen: a built bundle slip or a conversion result
// already shown to the subscriber feeds the card directly, so no
// hand pasted JSON is needed. Source and capture time are carried
// from that result only. A leg whose result carries no complete
// price (bookmaker, odds, source, capturedAt) gets no price at
// all, and the table says so. Nothing is filled in with now.
export function bestPriceLegsFromSlip(slip) {
  if (!slip || typeof slip !== 'object' || Array.isArray(slip)
      || !Array.isArray(slip.legs)) return [];
  return slip.legs.map((leg) => {
    const l = leg && typeof leg === 'object' && !Array.isArray(leg)
      ? leg : {};
    const game = typeof l.game === 'string' && l.game.trim() ? l.game
      : (l.home && l.away ? `${l.home} v ${l.away}` : '');
    const complete = typeof l.odds === 'number' && l.odds > 1
      && typeof l.bookmaker === 'string' && l.bookmaker.trim()
      && SOURCES.includes(l.source)
      && typeof l.capturedAt === 'string' && l.capturedAt.trim();
    return {
      game,
      market: typeof l.market === 'string' && l.market.trim()
        ? l.market : 'Board pick',
      selection: l.selection || l.outcome || l.pick || '',
      prices: Array.isArray(l.prices) ? l.prices
        : complete ? [{ bookmaker: l.bookmaker, odds: l.odds,
            source: l.source, capturedAt: l.capturedAt }] : [],
    };
  });
}

export function bestPriceTable(input = {}, nowMs = Date.now()) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'legs_required' };
  }
  if (unknown(input, ['sourceBookmaker', 'legs', 'slip'])) {
    return { ok: false, reason: 'unknown_fields' };
  }
  if (input.sourceBookmaker !== undefined
      && !text(input.sourceBookmaker, 40)) {
    return { ok: false, reason: 'source_bookmaker_invalid' };
  }
  if (input.legs !== undefined && input.slip !== undefined) {
    return { ok: false, reason: 'legs_and_slip' };
  }
  const legs = input.slip !== undefined
    ? bestPriceLegsFromSlip(input.slip) : input.legs;
  if (!Array.isArray(legs) || legs.length === 0) {
    return { ok: false, reason: 'legs_required' };
  }
  if (legs.length > BEST_PRICE_MAX_LEGS) {
    return { ok: false, reason: 'too_many_legs' };
  }
  const sourceBook = input.sourceBookmaker
    ? input.sourceBookmaker.trim().toLowerCase() : null;
  const seenLegs = new Set();
  const rows = [];
  for (let i = 0; i < legs.length; i += 1) {
    const leg = legs[i];
    if (!leg || typeof leg !== 'object' || Array.isArray(leg)) {
      return { ok: false, reason: 'leg_required', legIndex: i };
    }
    if (unknown(leg, ['game', 'market', 'selection', 'prices'])) {
      return { ok: false, reason: 'unknown_leg_fields', legIndex: i };
    }
    if (!text(leg.game, 80) || !text(leg.market, 60)
        || !text(leg.selection, 60)) {
      return { ok: false, reason: 'leg_invalid', legIndex: i };
    }
    const legKey = [leg.game, leg.market, leg.selection]
      .map((v) => v.trim().toLowerCase().replace(/\s+/g, ' ')).join('|');
    if (seenLegs.has(legKey)) {
      return { ok: false, reason: 'duplicate_leg', legIndex: i };
    }
    seenLegs.add(legKey);
    if (!Array.isArray(leg.prices)) {
      return { ok: false, reason: 'prices_required', legIndex: i };
    }
    if (leg.prices.length > BEST_PRICE_MAX_BOOKS_PER_LEG) {
      return { ok: false, reason: 'too_many_books', legIndex: i };
    }
    const prices = [];
    const seenBooks = new Set();
    for (const raw of leg.prices) {
      const cleaned = cleanPrice(raw, nowMs);
      if (!cleaned.ok) return { ...cleaned, legIndex: i };
      const bookKey = cleaned.price.bookmaker.toLowerCase();
      if (seenBooks.has(bookKey)) {
        return { ok: false, reason: 'duplicate_bookmaker', legIndex: i };
      }
      seenBooks.add(bookKey);
      prices.push(cleaned.price);
    }
    prices.sort((a, b) => b.odds - a.odds
      || a.bookmaker.localeCompare(b.bookmaker));
    const bestOdds = prices.length ? prices[0].odds : null;
    for (const p of prices) p.best = p.odds === bestOdds;
    const sourcePrice = sourceBook
      ? prices.find((p) => p.bookmaker.toLowerCase() === sourceBook) || null
      : null;
    rows.push({
      game: leg.game.trim(), market: leg.market.trim(),
      selection: leg.selection.trim(), prices,
      bestOdds,
      bestBookmakers: prices.filter((p) => p.best)
        .map((p) => p.bookmaker),
      bestBreakEvenWinRatePct: bestOdds ? breakEven(bestOdds) : null,
      sourceOdds: sourcePrice ? sourcePrice.odds : null,
      sourceBreakEvenWinRatePct: sourcePrice
        ? sourcePrice.breakEvenWinRatePct : null,
      breakEvenMovePp: sourcePrice && bestOdds
        ? round2(sourcePrice.breakEvenWinRatePct - breakEven(bestOdds))
        : null,
    });
  }
  const product = (values) => values.some((v) => v === null) ? null
    : round2(values.reduce((p, v) => p * v, 1));
  const bestTotalOdds = product(rows.map((r) => r.bestOdds));
  const sourceTotalOdds = sourceBook
    ? product(rows.map((r) => r.sourceOdds)) : null;
  const staleCount = rows.reduce((s, r) => s
    + r.prices.filter((p) => p.stale).length, 0);
  const lines = rows.map((r, i) => {
    if (!r.prices.length) {
      return `${i + 1}. ${r.game} - ${r.market}: ${r.selection}. `
        + 'No price in bundle or conversion data for this leg, '
        + 'so no best price is shown.';
    }
    const table = r.prices.map((p) => `${p.bookmaker} ${p.odds.toFixed(2)}`
      + `${p.best ? ' (best price)' : ''}${p.stale ? ' (stale)' : ''}`)
      .join(', ');
    const move = r.breakEvenMovePp === null ? ''
      : ` Break even win rate moves from `
        + `${r.sourceBreakEvenWinRatePct} percent at the source book `
        + `to ${r.bestBreakEvenWinRatePct} percent at the best price `
        + `(${r.breakEvenMovePp} points easier).`;
    return `${i + 1}. ${r.game} - ${r.market}: ${r.selection}. ${table}.`
      + move;
  });
  if (bestTotalOdds !== null) {
    lines.push(`Best price total odds ${bestTotalOdds.toFixed(2)}`
      + (sourceTotalOdds !== null
        ? ` against ${sourceTotalOdds.toFixed(2)} at the source book.`
        : '.'));
  }
  if (staleCount) {
    lines.push(`${staleCount} price${staleCount === 1 ? ' is' : 's are'} `
      + 'stale, captured over 15 minutes ago. Check before you book.');
  }
  return { ok: true, rows, legCount: rows.length,
    sourceBookmaker: input.sourceBookmaker
      ? input.sourceBookmaker.trim() : null,
    bestTotalOdds, sourceTotalOdds,
    bestTotalBreakEvenWinRatePct: bestTotalOdds
      ? breakEven(bestTotalOdds) : null,
    sourceTotalBreakEvenWinRatePct: sourceTotalOdds
      ? breakEven(sourceTotalOdds) : null,
    anyStale: staleCount > 0, staleCount,
    staleAfterMinutes: BEST_PRICE_STALE_AFTER_MS / 60000,
    lines, label: LABEL };
}
