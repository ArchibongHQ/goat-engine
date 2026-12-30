// User strategy builder, charged research. The user picks a strategy,
// a risk level, a leg count and an optional target total odds. The
// slip is built only from today's board selections, one leg per
// fixture, and the research balance is charged for the legs actually
// built. Insufficient balance refuses before anything is built or
// charged. This is a real charge on the local ledger, never a shadow
// or preview run. Tier decides the daily research allowance, the leg
// cap and which strategies unlock. Entitlement decides the tier,
// never the request body.

import { slipTrimmer } from './slip-tools.mjs';

export const STRATEGIES = Object.freeze([
  { id: 'story-first', name: 'Story-first market', risk: 'balanced', description: 'Strongest board story first, ranked by lower-bound value then confidence.' },
  { id: 'short-clean', name: 'Short clean slip', risk: 'low', description: 'Positive lower-bound value legs only. Ships short rather than padded.' },
  { id: 'goals-rich', name: 'Goals-rich priority', risk: 'balanced', description: 'Goals markets only: Over, GG and both-teams-to-score picks from the board.' },
  { id: 'asian-handicap-pivot', name: 'Asian Handicap pivot', risk: 'balanced', description: 'Asian Handicap board picks only. Never an Under selection.' },
  { id: 'lottery-labelled', name: 'Lottery ticket', risk: 'high', description: 'Long odds first, labelled lottery. Negative value legs live here only.' },
]);

export const RISKS = Object.freeze({
  low: { id: 'low', costPerLeg: 1, minConfidencePct: 60 },
  balanced: { id: 'balanced', costPerLeg: 1, minConfidencePct: 50 },
  high: { id: 'high', costPerLeg: 2, minConfidencePct: 0 },
});

// Tier variants: daily research units (Lagos day), leg cap, unlocked
// strategies. Free Trial holds no research balance, so a build is
// refused with the balance reason, not silently served.
export const TIER_RESEARCH = Object.freeze({
  'free-trial': { dailyUnits: 0, maxLegs: 0, strategies: [] },
  jjc: { dailyUnits: 5, maxLegs: 5, strategies: ['story-first', 'short-clean'] },
  'obong-owo': { dailyUnits: 20, maxLegs: 10, strategies: ['story-first', 'short-clean', 'goals-rich', 'asian-handicap-pivot'] },
  odogwu: { dailyUnits: 50, maxLegs: 20, strategies: ['story-first', 'short-clean', 'goals-rich', 'asian-handicap-pivot', 'lottery-labelled'] },
});

export function researchCost({ legs, risk }) {
  return legs * RISKS[risk].costPerLeg;
}

const round2 = (v) => Math.round(v * 100) / 100;
// Engine rule: never an Under selection, never GG-No. The builder
// drops such a board pick rather than shipping it under any strategy.
const banned = (pick) => /\bunder\b/i.test(pick || '')
  || /\b(gg|btts|both teams to score)\b[^a-z]*no\b/i.test(pick || '');

function strategyFilter(strategy) {
  switch (strategy) {
    case 'short-clean': return (f) => f.lbEv !== null && f.lbEv > 0;
    case 'goals-rich': return (f) => /\bover\b|\bgg\b|both teams|btts/i.test(f.pick || '');
    case 'asian-handicap-pivot': return (f) => /asian handicap|\bhandicap\b/i.test(f.pick || '');
    default: return () => true;
  }
}

function ranker(strategy) {
  const ev = (f) => f.lbEv ?? -9;
  const conf = (f) => f.confidencePct ?? 0;
  if (strategy === 'lottery-labelled') return (a, b) => (b.odds - a.odds) || (conf(b) - conf(a));
  if (strategy === 'short-clean' || strategy === 'goals-rich' || strategy === 'asian-handicap-pivot') {
    return (a, b) => (conf(b) - conf(a)) || (ev(b) - ev(a));
  }
  return (a, b) => (ev(b) - ev(a)) || (conf(b) - conf(a));
}

// Pure slip build from a loaded board. Stops at the leg count, or
// earlier once the target total odds is reached. A short slip stays
// short and says so in shortfall; it is never padded.
export function buildSlip({ board, strategy, risk, legs, targetOdds = null }) {
  const minConf = RISKS[risk].minConfidencePct;
  const seen = new Set();
  const pool = (board?.fixtures || [])
    .filter((f) => f.decision === 'selection' && f.pick && typeof f.odds === 'number' && f.odds > 1)
    .filter((f) => !banned(f.pick))
    .filter(strategyFilter(strategy))
    .filter((f) => minConf === 0 || (typeof f.confidencePct === 'number' && f.confidencePct >= minConf))
    .filter((f) => { const k = f.eventId || `${f.home}|${f.away}`; if (seen.has(k)) return false; seen.add(k); return true; })
    .sort(ranker(strategy));
  const chosen = [];
  let combined = 1;
  for (const f of pool) {
    if (chosen.length >= legs) break;
    if (targetOdds !== null && chosen.length > 0 && combined >= targetOdds) break;
    // Board prices are the bundle prices at the source book, captured
    // when the bundle was generated. No generated time, no price claim.
    chosen.push({
      eventId: f.eventId, home: f.home, away: f.away, league: f.league,
      kickoffWat: f.kickoffWat, pick: f.pick, odds: f.odds,
      market: f.market || null, selection: f.selection || null,
      bookmaker: 'SportyBet', source: 'bundle',
      capturedAt: board?.generatedAt || null,
      confidencePct: f.confidencePct, lbEv: f.lbEv, rationale: f.rationale,
    });
    combined *= f.odds;
  }
  return {
    strategy, risk,
    lottery: strategy === 'lottery-labelled',
    boardDate: board?.date || null,
    requestedLegs: legs,
    legs: chosen,
    combinedOdds: chosen.length ? round2(combined) : null,
    targetOdds,
    targetMet: targetOdds === null ? null : chosen.length > 0 && combined >= targetOdds,
    shortfall: Math.max(0, legs - chosen.length),
    trimmer: slipTrimmer(chosen),
    note: chosen.length < legs
      ? 'Built short from today board picks. Empty places are never padded.'
      : 'Built from today board picks only.',
  };
}

// Charged build against the dashboard store. boardForTierBoard is the
// raw loaded board; this function is the only gate, so it checks the
// tier variant and the balance before it touches a pick.
export function createStrategyBuilder({ db, payments, now = () => Date.now(), loadRawBoard, lagosDayKey, nextLagosMidnight }) {
  const ledger = () => { db.data.researchLedger = db.data.researchLedger || []; return db.data.researchLedger; };
  const tierOf = (userId) => payments.entitlementFor(userId)?.tier || 'free-trial';
  function balance(userId) {
    const rawTier = tierOf(userId);
    // Own-property lookup: an unknown tier such as constructor
    // must fall to Free Trial, never read the prototype chain.
    const tier = Object.hasOwn(TIER_RESEARCH, rawTier)
      ? rawTier : 'free-trial';
    const variant = TIER_RESEARCH[tier];
    const day = lagosDayKey(now());
    const used = ledger().filter((r) => r.userId === userId && r.day === day)
      .reduce((a, r) => a + r.units, 0);
    return {
      tier, units: Math.max(0, variant.dailyUnits - used), used,
      allowance: variant.dailyUnits, resetsAt: nextLagosMidnight(now()),
      maxLegs: variant.maxLegs, strategies: [...variant.strategies],
    };
  }
  const refuse = (reason, userId, extra = {}) => ({
    ok: false, reason, slip: null, chargedUnits: 0,
    researchBalance: balance(userId), ...extra,
  });
  return {
    balance,
    catalogue(userId) {
      const b = balance(userId);
      return {
        strategies: STRATEGIES.map((s) => ({ ...s, unlocked: b.strategies.includes(s.id) })),
        risks: Object.values(RISKS),
        tierVariant: { tier: b.tier, dailyUnits: b.allowance, maxLegs: b.maxLegs, strategies: b.strategies },
      };
    },
    build(userId, input = {}) {
      const { strategy, risk, legs, targetOdds = null, idempotencyKey = null } = input || {};
      if (idempotencyKey !== null && (typeof idempotencyKey !== 'string' || !idempotencyKey || idempotencyKey.length > 80)) {
        return refuse('invalid_idempotency_key', userId);
      }
      if (idempotencyKey) {
        const prior = ledger().find((r) => r.userId === userId && r.idempotencyKey === idempotencyKey);
        if (prior) return { ok: true, replayed: true, slip: prior.slip, chargedUnits: prior.units, researchBalance: balance(userId) };
      }
      if (!STRATEGIES.some((s) => s.id === strategy)) return refuse('unknown_strategy', userId);
      if (!Object.hasOwn(RISKS, risk || '')) return refuse('unknown_risk', userId);
      if (!Number.isInteger(legs) || legs < 1) return refuse('invalid_legs', userId);
      if (targetOdds !== null && (typeof targetOdds !== 'number' || !Number.isFinite(targetOdds) || targetOdds <= 1 || targetOdds > 10000)) {
        return refuse('invalid_target_odds', userId);
      }
      const b = balance(userId);
      if (!b.strategies.includes(strategy)) {
        // Free Trial holds no balance at all: name the balance, so the
        // refusal reads the same wherever the user meets it.
        return refuse(b.allowance === 0 ? 'insufficient_research_balance' : 'strategy_not_in_tier', userId,
          { costUnits: researchCost({ legs, risk }) });
      }
      if (legs > b.maxLegs) return refuse('tier_leg_limit', userId, { maxLegs: b.maxLegs });
      const board = loadRawBoard();
      if (!board || board.status !== 'published') {
        return refuse('no_board_published', userId, { costUnits: researchCost({ legs, risk }) });
      }
      const slip = buildSlip({ board, strategy, risk, legs, targetOdds });
      if (!slip.legs.length) {
        return refuse('no_board_picks_match', userId, { costUnits: researchCost({ legs, risk }), slip: null });
      }
      // Charge only the legs actually built. A short slip, or one that
      // reaches its target odds early, costs less. If the balance
      // cannot cover that real cost, the slip is withheld and the
      // refusal charges nothing.
      const chargedUnits = researchCost({ legs: slip.legs.length, risk });
      if (b.units < chargedUnits) {
        return refuse('insufficient_research_balance', userId, { costUnits: chargedUnits });
      }
      const row = {
        userId, day: lagosDayKey(now()), units: chargedUnits,
        strategy, risk, requestedLegs: legs, builtLegs: slip.legs.length,
        targetOdds, combinedOdds: slip.combinedOdds, boardDate: slip.boardDate,
        idempotencyKey, slip, at: new Date(now()).toISOString(),
      };
      ledger().push(row);
      db.data.historyEvents = db.data.historyEvents || [];
      db.data.historyEvents.push({ userId, kind: 'strategy_builder', detail: { strategy, risk, legs: slip.legs.length, chargedUnits }, at: row.at });
      db.audit('dashboard.strategy_builder_charged', { userId, strategy, risk, units: chargedUnits }, now());
      db.save();
      return { ok: true, slip, chargedUnits, researchBalance: balance(userId) };
    },
  };
}
