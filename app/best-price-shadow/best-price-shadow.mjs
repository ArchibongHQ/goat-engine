// Shadow odds comparison and best price, record only.
//
// This module never fetches a bookmaker, never books a code and never
// changes a pick. Adapters hand it price snapshots they already hold.
// Every result is tagged shadow with pickChanges 0, so a caller cannot
// mistake it for a live recommendation. No public claim is allowed
// until every book passes 20 of 20 adapter proof and the coverage
// gate below passes on a real sample. See
// docs/BEST-PRICE-SHADOW-2026-12-19.md for the UI and API contract.
//
// Identity is exact or the quote is refused: same fixture, and same
// market name plus specifier plus outcome. A market id on its own is
// never identity, because ids differ per book and lines move.

export const SHADOW_TAG = 'shadow';
export const STALE_AFTER_MS = 15 * 60 * 1000;
export const FUTURE_SKEW_MS = 5 * 60 * 1000;
export const MAX_LEGS = 50;
export const PROOF_LEGS_REQUIRED = 20;
export const COVERAGE_MIN_LEGS = 20;

// The eight books in scope. route is what the roadmap records today,
// not a claim: only SportyBet code booking and the Betway link are
// live. Every other route stays unproven until its 20 of 20 proof.
export const BOOKS = Object.freeze([
  { id: 'sportybet', name: 'SportyBet', route: 'code', routeProof: 'live' },
  { id: 'betking', name: 'BetKing', route: 'code', routeProof: 'unproven' },
  { id: 'bet9ja', name: 'Bet9ja', route: 'code', routeProof: 'unproven' },
  { id: 'msport', name: 'MSport', route: 'code', routeProof: 'unproven' },
  { id: 'football.com', name: 'Football.com', route: 'code', routeProof: 'unproven' },
  { id: 'bangbet', name: 'Bangbet', route: 'code', routeProof: 'unproven' },
  { id: 'betway', name: 'Betway', route: 'link-only', routeProof: 'live-link' },
  { id: 'betpawa', name: 'betPawa', route: 'code', routeProof: 'unproven' },
]);
const BOOK_BY_ID = new Map(BOOKS.map((b, i) => [b.id, { ...b, order: i }]));

const LABEL = 'Shadow comparison only. Prices are as captured by each '
  + 'adapter at the time shown and can move or close before booking. '
  + 'Stale, suspended and mismatched prices never win. This changes '
  + 'no pick. Analysis only. Picks can lose. 18+';

const round2 = (n) => Math.round(n * 100) / 100;
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const unknown = (obj, fields) => Object.keys(obj).some((k) => !fields.includes(k));
const text = (v, max) => typeof v === 'string' && v.trim().length > 0
  && v.trim().length <= max;
const norm = (v) => v.trim().toLowerCase().replace(/\s+/g, ' ');
const parseMs = (v) => (typeof v === 'string' ? Date.parse(v) : NaN);

// Fixture identity: a Sportradar event id when present, plus home,
// away and kickoff minute. A quote must match the leg on every field
// the leg carries. A leg with an event id refuses a quote without
// one, because name matching alone is not exact identity.
function cleanFixture(f) {
  if (!isObj(f) || unknown(f, ['eventId', 'home', 'away', 'kickoffAt', 'league'])) {
    return null;
  }
  if (!text(f.home, 80) || !text(f.away, 80)) return null;
  const kickoffMs = parseMs(f.kickoffAt);
  if (!Number.isFinite(kickoffMs)) return null;
  if (f.eventId !== undefined && !text(String(f.eventId), 40)) return null;
  if (f.league !== undefined && !text(f.league, 80)) return null;
  return {
    eventId: f.eventId === undefined ? null : String(f.eventId).trim(),
    home: f.home.trim(), away: f.away.trim(),
    league: f.league ? f.league.trim() : null,
    kickoffAt: new Date(kickoffMs).toISOString(), kickoffMs,
  };
}

function fixtureMatches(leg, quote) {
  if (leg.eventId !== null && quote.eventId !== leg.eventId) return false;
  if (quote.eventId !== null && leg.eventId !== null
      && quote.eventId !== leg.eventId) return false;
  return norm(leg.home) === norm(quote.home)
    && norm(leg.away) === norm(quote.away)
    && Math.floor(leg.kickoffMs / 60000)
      === Math.floor(quote.kickoffMs / 60000);
}

// Market identity is name plus specifier plus outcome, all three
// required as text. Specifier may be an empty string only when the
// market truly has no line, and it must still match the leg exactly.
function cleanMarket(m) {
  if (!isObj(m) || unknown(m, ['name', 'specifier', 'outcome', 'marketId'])) {
    return null;
  }
  if (!text(m.name, 80) || !text(m.outcome, 80)) return null;
  if (typeof m.specifier !== 'string' || m.specifier.length > 80) return null;
  return {
    name: m.name.trim(), specifier: m.specifier.trim(),
    outcome: m.outcome.trim(),
    // Carried for adapter debugging only. Never used to match.
    marketId: m.marketId === undefined ? null : String(m.marketId),
  };
}

const marketMatches = (a, b) => norm(a.name) === norm(b.name)
  && norm(a.specifier) === norm(b.specifier)
  && norm(a.outcome) === norm(b.outcome);

function cleanBonus(bonus) {
  if (bonus === undefined) return { ok: true, bonus: null };
  if (!isObj(bonus)
      || unknown(bonus, ['type', 'boostPct', 'termsRef', 'minLegs'])) {
    return { ok: false };
  }
  if (!text(bonus.type, 40)) return { ok: false };
  if (bonus.boostPct !== undefined
      && (typeof bonus.boostPct !== 'number'
        || !Number.isFinite(bonus.boostPct)
        || bonus.boostPct <= 0 || bonus.boostPct > 500)) return { ok: false };
  if (bonus.termsRef !== undefined && !text(bonus.termsRef, 120)) {
    return { ok: false };
  }
  if (bonus.minLegs !== undefined
      && (!Number.isInteger(bonus.minLegs) || bonus.minLegs < 1
        || bonus.minLegs > MAX_LEGS)) return { ok: false };
  return { ok: true, bonus: {
    type: bonus.type.trim(),
    boostPct: bonus.boostPct ?? null,
    termsRef: bonus.termsRef ? bonus.termsRef.trim() : null,
    minLegs: bonus.minLegs ?? null,
  } };
}

function cleanQuote(raw, leg, nowMs, bonusValuer) {
  const reject = (reason) => ({ ok: false, reason,
    book: isObj(raw) && typeof raw.book === 'string' ? raw.book : null });
  if (!isObj(raw) || unknown(raw, ['book', 'fixture', 'market', 'odds',
    'previousOdds', 'capturedAt', 'status', 'bonus'])) {
    return reject('quote_fields_invalid');
  }
  const book = BOOK_BY_ID.get(norm(String(raw.book ?? '')));
  if (!book) return reject('book_not_in_scope');
  const fixture = cleanFixture(raw.fixture);
  if (!fixture) return reject('fixture_identity_invalid');
  if (!fixtureMatches(leg.fixture, fixture)) {
    return reject('fixture_mismatch');
  }
  const market = cleanMarket(raw.market);
  if (!market) return reject('market_identity_invalid');
  if (!marketMatches(leg.market, market)) return reject('market_mismatch');
  if (typeof raw.odds !== 'number' || !Number.isFinite(raw.odds)
      || raw.odds <= 1 || raw.odds > 1000) return reject('odds_invalid');
  if (raw.previousOdds !== undefined
      && (typeof raw.previousOdds !== 'number'
        || !Number.isFinite(raw.previousOdds) || raw.previousOdds <= 1)) {
    return reject('previous_odds_invalid');
  }
  const capturedMs = parseMs(raw.capturedAt);
  if (!Number.isFinite(capturedMs) || capturedMs > nowMs + FUTURE_SKEW_MS) {
    return reject('captured_at_invalid');
  }
  const status = raw.status ?? 'open';
  if (!['open', 'suspended', 'closed'].includes(status)) {
    return reject('status_invalid');
  }
  const { ok, bonus } = cleanBonus(raw.bonus);
  if (!ok) return reject('bonus_invalid');

  const ageMs = Math.max(0, nowMs - capturedMs);
  const stale = ageMs > STALE_AFTER_MS;
  const kickedOff = nowMs >= leg.fixture.kickoffMs;
  const repriced = raw.previousOdds !== undefined
    && raw.previousOdds !== raw.odds;
  // Bonus value is a hook, never folded into the headline price. The
  // raw odds decide best price. An effective price is shown apart,
  // flagged bonus dependent, only when terms carry a boost figure or
  // an injected valuer returns one. A throwing valuer is isolated.
  let effectiveOdds = null;
  let bonusNote = null;
  if (bonus && bonus.boostPct !== null) {
    effectiveOdds = round2(1 + (raw.odds - 1) * (1 + bonus.boostPct / 100));
    bonusNote = 'Boost applied to profit only. Terms decide eligibility.';
  }
  if (bonusValuer) {
    try {
      const valued = bonusValuer({ book: book.id, odds: raw.odds, bonus });
      if (isObj(valued) && typeof valued.effectiveOdds === 'number'
          && Number.isFinite(valued.effectiveOdds)
          && valued.effectiveOdds > 1 && valued.effectiveOdds <= 1000) {
        effectiveOdds = round2(valued.effectiveOdds);
        bonusNote = text(valued.note, 200) ? valued.note.trim() : bonusNote;
      }
    } catch { bonusNote = 'Bonus value unavailable. Raw price stands.'; }
  }
  const eligible = status === 'open' && !stale && !kickedOff;
  return { ok: true, quote: {
    book: book.id, bookName: book.name, route: book.route,
    routeProof: book.routeProof, odds: raw.odds,
    previousOdds: raw.previousOdds ?? null,
    repriced,
    repriceDirection: repriced
      ? (raw.odds > raw.previousOdds ? 'up' : 'down') : null,
    capturedAt: new Date(capturedMs).toISOString(),
    ageSeconds: Math.round(ageMs / 1000), stale, status, kickedOff,
    eligible,
    ineligibleReason: eligible ? null
      : kickedOff ? 'kicked_off' : stale ? 'stale' : status,
    bonus, effectiveOdds, bonusDependent: effectiveOdds !== null,
    bonusNote, breakEvenWinRatePct: round2(100 / raw.odds),
    order: book.order,
  } };
}

// input: { legs: [{ fixture, market, pickOdds?, quotes: [...] }] }
// options: { nowMs?, bonusValuer? }
// The pick itself is read, never written. Rows echo it unchanged.
export function compareShadowPrices(input = {}, options = {}) {
  const nowMs = options.nowMs ?? Date.now();
  if (!isObj(input) || unknown(input, ['legs'])
      || !Array.isArray(input.legs) || input.legs.length === 0) {
    return { ok: false, reason: 'legs_required', shadow: true, pickChanges: 0 };
  }
  if (input.legs.length > MAX_LEGS) {
    return { ok: false, reason: 'too_many_legs', shadow: true, pickChanges: 0 };
  }
  const rows = [];
  const bookLegsQuoted = Object.fromEntries(BOOKS.map((b) => [b.id, 0]));
  for (let i = 0; i < input.legs.length; i += 1) {
    const rawLeg = input.legs[i];
    if (!isObj(rawLeg)
        || unknown(rawLeg, ['fixture', 'market', 'pickOdds', 'quotes'])) {
      return { ok: false, reason: 'leg_fields_invalid', legIndex: i,
        shadow: true, pickChanges: 0 };
    }
    const fixture = cleanFixture(rawLeg.fixture);
    const market = cleanMarket(rawLeg.market);
    if (!fixture || !market || !Array.isArray(rawLeg.quotes)
        || rawLeg.quotes.length > BOOKS.length) {
      return { ok: false, reason: 'leg_invalid', legIndex: i,
        shadow: true, pickChanges: 0 };
    }
    if (rawLeg.pickOdds !== undefined
        && (typeof rawLeg.pickOdds !== 'number'
          || !Number.isFinite(rawLeg.pickOdds) || rawLeg.pickOdds <= 1)) {
      return { ok: false, reason: 'pick_odds_invalid', legIndex: i,
        shadow: true, pickChanges: 0 };
    }
    const leg = { fixture, market };
    const prices = [];
    const rejected = [];
    const seen = new Set();
    for (const raw of rawLeg.quotes) {
      const cleaned = cleanQuote(raw, leg, nowMs, options.bonusValuer);
      if (!cleaned.ok) { rejected.push(cleaned); continue; }
      if (seen.has(cleaned.quote.book)) {
        rejected.push({ ok: false, reason: 'duplicate_book',
          book: cleaned.quote.book });
        continue;
      }
      seen.add(cleaned.quote.book);
      prices.push(cleaned.quote);
    }
    prices.sort((a, b) => b.odds - a.odds || a.order - b.order);
    const eligible = prices.filter((p) => p.eligible);
    const bestOdds = eligible.length ? eligible[0].odds : null;
    for (const p of prices) {
      p.best = p.eligible && p.odds === bestOdds;
      delete p.order;
      bookLegsQuoted[p.book] += 1;
    }
    const bestEffective = eligible
      .filter((p) => p.effectiveOdds !== null)
      .sort((a, b) => b.effectiveOdds - a.effectiveOdds)[0] ?? null;
    const quotedBooks = prices.map((p) => p.book);
    rows.push({
      legIndex: i,
      fixture: { eventId: fixture.eventId, home: fixture.home,
        away: fixture.away, league: fixture.league,
        kickoffAt: fixture.kickoffAt },
      market: { name: market.name, specifier: market.specifier,
        outcome: market.outcome },
      pickOdds: rawLeg.pickOdds ?? null,
      prices, rejected,
      bestOdds,
      bestBooks: prices.filter((p) => p.best).map((p) => p.book),
      bestEffectiveOdds: bestEffective ? bestEffective.effectiveOdds : null,
      bestEffectiveBook: bestEffective ? bestEffective.book : null,
      gainVsPickPct: bestOdds !== null && rawLeg.pickOdds
        ? round2((bestOdds / rawLeg.pickOdds - 1) * 100) : null,
      coverage: {
        quoted: quotedBooks.length, ofBooks: BOOKS.length,
        missingBooks: BOOKS.map((b) => b.id)
          .filter((id) => !quotedBooks.includes(id)),
        eligibleBooks: eligible.length,
      },
    });
  }
  const coverage = {
    sampleLegs: rows.length,
    legsWithBestPrice: rows.filter((r) => r.bestOdds !== null).length,
    legsWithTwoOrMoreEligible:
      rows.filter((r) => r.coverage.eligibleBooks >= 2).length,
    bookLegsQuoted,
    bookCoveragePct: Object.fromEntries(BOOKS.map((b) => [b.id,
      round2((bookLegsQuoted[b.id] / rows.length) * 100)])),
  };
  return {
    ok: true, shadow: true, mode: SHADOW_TAG, pickChanges: 0,
    affectsSelection: false, claimAllowed: false,
    generatedAt: new Date(nowMs).toISOString(),
    staleAfterMinutes: STALE_AFTER_MS / 60000,
    books: BOOKS.map(({ id, name, route, routeProof }) =>
      ({ id, name, route, routeProof })),
    rows, coverage, label: LABEL,
  };
}

// Compare two snapshots of the same leg prices. A price that moved is
// a reprice, a price that vanished is dropped, a price past the stale
// window in the newer snapshot is stale. Nothing here rebooks or
// substitutes a leg. The caller shows the change and asks again.
export function diffSnapshots(previous = {}, current = {}) {
  const key = (p) => p.book;
  const prev = new Map((previous.prices ?? []).map((p) => [key(p), p]));
  const curr = new Map((current.prices ?? []).map((p) => [key(p), p]));
  const changes = [];
  for (const [book, now] of curr) {
    const before = prev.get(book);
    if (!before) changes.push({ book, change: 'new', odds: now.odds });
    else if (before.odds !== now.odds) {
      changes.push({ book, change: 'repriced', from: before.odds,
        to: now.odds, direction: now.odds > before.odds ? 'up' : 'down' });
    } else if (now.stale && !before.stale) {
      changes.push({ book, change: 'stale', odds: now.odds });
    } else if (now.status !== before.status) {
      changes.push({ book, change: 'status', from: before.status,
        to: now.status });
    }
  }
  for (const [book, before] of prev) {
    if (!curr.has(book)) {
      changes.push({ book, change: 'dropped', odds: before.odds });
    }
  }
  return { shadow: true, pickChanges: 0, changes,
    needsReconfirm: changes.some((c) =>
      ['repriced', 'dropped', 'status'].includes(c.change)) };
}

// The claim gate. Public copy may name a book as proven only when
// that book passed 20 of 20 exact legs both ways, and the coverage
// sample covers at least COVERAGE_MIN_LEGS legs with every book
// quoted at least once. Until then claimAllowed stays false and the
// surface must keep the shadow label.
export function evaluateProofGate({ adapterProof = {}, coverage = null } = {}) {
  const perBook = BOOKS.map((b) => {
    const proof = adapterProof[b.id] ?? {};
    const proven = proof.legsProven === PROOF_LEGS_REQUIRED
      && proof.legsTotal === PROOF_LEGS_REQUIRED
      && proof.bothDirections === true;
    return { book: b.id, proven,
      legsProven: proof.legsProven ?? 0,
      legsTotal: proof.legsTotal ?? 0 };
  });
  const coverageProven = isObj(coverage)
    && coverage.sampleLegs >= COVERAGE_MIN_LEGS
    && BOOKS.every((b) => (coverage.bookLegsQuoted?.[b.id] ?? 0) > 0);
  return {
    shadow: true, pickChanges: 0, perBook,
    adapterProofComplete: perBook.every((b) => b.proven),
    coverageProven,
    claimAllowed: perBook.every((b) => b.proven) && coverageProven,
    required: { legsPerBook: PROOF_LEGS_REQUIRED,
      bothDirections: true, coverageMinLegs: COVERAGE_MIN_LEGS },
  };
}
