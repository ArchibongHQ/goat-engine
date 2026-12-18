// CP-32 identity matching with exact market, specifier and outcome.
//
// A source leg converts only to a target candidate that is the same
// event (by event id, never by name alone) with the exact same
// market, specifier and outcome. Anything else drops with a reason:
// ambiguous duplicates, a near match on specifier, outcome or market,
// a candidate with no event id, or no candidate for the event at
// all. The matcher never guesses between candidates. Every drop is
// logged with the source name and the target names it refused, so a
// skipped leg can always be explained after the fact.
//
// Inputs are supplied facts only. This module makes no bookmaker
// call and mints no code; live candidate fetching is owed elsewhere.

function text(value, field) {
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  if (typeof value !== 'string' || !value.trim()) {
    throw new Error(`identity ${field} is required`);
  }
  return value.trim();
}

function specifier(value) {
  if (value === null || value === undefined || value === '') return '';
  return text(value, 'specifier');
}

function normalise(leg, role) {
  if (!leg || typeof leg !== 'object' || Array.isArray(leg)) {
    throw new Error(`identity ${role} must be an object`);
  }
  return {
    bookmaker: text(leg.bookmaker, `${role} bookmaker`),
    eventId: leg.eventId === null || leg.eventId === undefined || leg.eventId === ''
      ? '' : text(leg.eventId, `${role} eventId`),
    eventName: text(leg.eventName, `${role} eventName`),
    market: text(leg.market, `${role} market`),
    specifier: specifier(leg.specifier),
    outcome: text(leg.outcome, `${role} outcome`),
  };
}

export function createDropLog() {
  const rows = [];
  return {
    record(drop) { rows.push(Object.freeze({ ...drop })); },
    entries() { return [...rows]; },
  };
}

export function matchIdentity({ source, candidates, dropLog = null } = {}) {
  const src = normalise(source, 'source');
  if (!src.eventId) throw new Error('identity source eventId is required');
  if (!Array.isArray(candidates)) throw new Error('identity candidates must be an array');
  const pool = candidates.map((c) => ({ raw: c, id: normalise(c, 'candidate') }));

  const drop = (reason, refused) => {
    const entry = {
      reason,
      source: { bookmaker: src.bookmaker, eventId: src.eventId, eventName: src.eventName,
        market: src.market, specifier: src.specifier, outcome: src.outcome },
      targetBookmakers: [...new Set(refused.map((c) => c.id.bookmaker))],
      targetNames: refused.map((c) => c.id.eventName),
    };
    if (dropLog) dropLog.record(entry);
    return { ok: false, reason, flags: [reason], drop: entry };
  };

  const sameEvent = pool.filter((c) => c.id.eventId === src.eventId);
  if (sameEvent.length === 0) {
    const nameless = pool.filter((c) => !c.id.eventId && c.id.eventName === src.eventName);
    if (nameless.length > 0) return drop('event-id-missing', nameless);
    return drop('no-candidate-for-event', []);
  }

  const exact = sameEvent.filter((c) => c.id.market === src.market
    && c.id.specifier === src.specifier && c.id.outcome === src.outcome);
  if (exact.length === 1) {
    return { ok: true, match: exact[0].raw, flags: ['exact-identity'] };
  }
  if (exact.length > 1) return drop('ambiguous-identity', exact);

  // No exact candidate. Name the closest refusal honestly: a market
  // match with the wrong specifier or outcome is a different bet,
  // and a different market on the same event is not a substitute.
  const sameMarket = sameEvent.filter((c) => c.id.market === src.market);
  if (sameMarket.some((c) => c.id.specifier !== src.specifier && c.id.outcome === src.outcome)) {
    return drop('specifier-mismatch', sameMarket);
  }
  if (sameMarket.some((c) => c.id.specifier === src.specifier && c.id.outcome !== src.outcome)) {
    return drop('outcome-mismatch', sameMarket);
  }
  if (sameMarket.length > 0) return drop('specifier-mismatch', sameMarket);
  return drop('market-mismatch', sameEvent);
}

export function matchLegs(legs, { dropLog = createDropLog() } = {}) {
  if (!Array.isArray(legs)) throw new Error('identity legs must be an array');
  const matched = [];
  const dropped = [];
  for (const leg of legs) {
    const out = matchIdentity({ ...leg, dropLog });
    if (out.ok) matched.push(out);
    else dropped.push(out);
  }
  return {
    matched, dropped, dropLog,
    label: 'Exact identity only: same event id, market, specifier and outcome. '
      + 'Near matches drop with a logged reason and are never guessed.',
  };
}
