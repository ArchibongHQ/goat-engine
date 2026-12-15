// Conversion stub: equivalent-only, always flagged, quota charged on any
// attempt, booking is a share-code stub. No network, no bookmaker login,
// no stake. A leg with no equivalent mapping is flagged and blocks the
// code; nothing is ever silently substituted with a near market.
import { createHash } from 'node:crypto';
import { credentialFieldIn } from './auth.js';

const key = leg => `${leg.market}:${leg.selection}`;

function shareCode(targetBookmaker, legs) {
  const canonical = JSON.stringify({
    targetBookmaker,
    legs: legs.map(l => [l.fixtureId, l.market, l.selection])
      .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b))),
  });
  return `STUB-${createHash('sha256').update(canonical).digest('hex').slice(0, 12).toUpperCase()}`;
}

// mappings: { "market:selection": { market, selection, equivalent: true } }
export function convertSlip({ quota, userId, legs, targetBookmaker, mappings = {}, ...rest } = {}) {
  if (!quota || !userId) return { ok: false, reason: 'missing_quota_or_user', charged: false, flagged: true, flags: ['not_attempted'] };
  const charge = quota.tryCharge(userId); // charged first: any attempt counts
  if (!charge.ok) return { ok: false, reason: charge.reason, charged: false, flagged: true, flags: ['quota_exhausted'] };
  const fail = (reason, flags, legFlags = []) =>
    ({ ok: false, reason, charged: true, quota: charge, flagged: true, flags, legFlags, booking: null });

  const bad = credentialFieldIn(rest);
  if (bad) return fail(`credential_field_rejected:${bad}`, ['credential_field_rejected']);
  if ('stake' in rest || 'stakeMinor' in rest) return fail('stake_not_supported', ['stake_rejected']);
  if (!targetBookmaker || typeof targetBookmaker !== 'string') return fail('missing_target_bookmaker', ['invalid_input']);
  if (!Array.isArray(legs) || legs.length === 0) return fail('no_legs', ['invalid_input']);

  const legFlags = [];
  const converted = legs.map(leg => {
    if (!leg?.fixtureId || !leg?.market || !leg?.selection) {
      legFlags.push({ fixtureId: leg?.fixtureId ?? null, reason: 'invalid_leg' });
      return null;
    }
    const m = mappings[key(leg)];
    if (!m) { legFlags.push({ fixtureId: leg.fixtureId, reason: 'no_equivalent_mapping' }); return null; }
    if (m.equivalent !== true) { legFlags.push({ fixtureId: leg.fixtureId, reason: 'non_equivalent_mapping' }); return null; }
    return Object.freeze({
      fixtureId: leg.fixtureId, from: { market: leg.market, selection: leg.selection },
      market: m.market, selection: m.selection, equivalent: true,
    });
  });
  if (legFlags.length) return fail('equivalent_only_violation', ['equivalent_only'], legFlags);

  return {
    ok: true, charged: true, quota: charge,
    flagged: true, flags: ['converted_equivalent_only'], legFlags: [],
    targetBookmaker, legs: converted,
    booking: Object.freeze({
      shareCode: shareCode(targetBookmaker, converted),
      status: 'stub_not_booked', network: false, login: false, stakePlaced: false,
    }),
  };
}
