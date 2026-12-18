// Live scores and slip tracking (Promise 7). Day-one route is AI
// search, not a licensed feed. The provider is injected by the caller;
// with no provider, or a provider that returns nothing usable, the
// answer is unavailable and every tracked leg stays unknown. A score
// is never invented, and a leg is never marked won or lost from a
// score alone: settlement stays with the scored record.
const norm = (v) => String(v ?? '').trim().toLowerCase().replace(/\s+/g, ' ');

// legs: [{ fixtureId, home, away, market, selection }]
// provider: async (fixtures) => normalized scores, each with home, away,
// where fixtures is team names only, [{ home, away }], so no user,
// market or selection data reaches the search provider. Older
// providers that take no argument keep working.
// homeGoals, awayGoals, sourceUrl, observedAt and stale, as produced
// by normalizeAiSearchScores in product.mjs.
export async function trackSlip(legs, { provider = null } = {}) {
  const tracked = (Array.isArray(legs) ? legs : []).slice(0, 50).map((l) => ({
    fixtureId: l?.fixtureId ?? null, home: l?.home ?? null, away: l?.away ?? null,
    market: l?.market ?? null, selection: l?.selection ?? null,
    state: 'unknown', score: null,
  }));
  const base = { licensedFeed: false, source: 'ai_search', legs: tracked };
  if (typeof provider !== 'function') {
    return { ...base, status: 'unavailable', scores: [],
      label: 'Live scores are unavailable right now. No search provider is wired, so no score is shown and no leg is guessed.' };
  }
  let scores;
  try {
    scores = await provider(tracked.map((l) => ({ home: l.home, away: l.away })));
  } catch {
    return { ...base, status: 'unavailable', scores: [],
      label: 'Live scores are unavailable right now. The search provider failed, so no score is shown and no leg is guessed.' };
  }
  const usable = (Array.isArray(scores) ? scores : []).filter(
    (s) => s?.home && s?.away && s?.sourceUrl && s?.observedAt);
  if (!usable.length) {
    return { ...base, status: 'unavailable', scores: [],
      label: 'Live scores are unavailable right now. No sourced result came back, so no score is shown and no leg is guessed.' };
  }
  for (const leg of tracked) {
    const hit = usable.find((s) => norm(s.home) === norm(leg.home)
      && norm(s.away) === norm(leg.away));
    if (hit) {
      leg.state = hit.finished ? 'finished' : hit.stale ? 'stale' : 'live';
      leg.score = { homeGoals: hit.homeGoals, awayGoals: hit.awayGoals,
        minute: hit.minute ?? null, sourceUrl: hit.sourceUrl,
        observedAt: hit.observedAt, stale: Boolean(hit.stale),
        finished: hit.finished === true };
    }
  }
  return { ...base, status: 'ai_search', scores: usable,
    label: 'Scores come from AI search, not a licensed feed. Check the source and time on each score. Legs with no sourced score stay unknown.' };
}
