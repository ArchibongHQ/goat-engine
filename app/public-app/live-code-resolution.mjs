// PROD-014: guest tools must not present supplied legs as a live
// resolved code. Live resolution runs through an injected resolver
// (the bookmaker route owned by the pipeline lane). With no
// resolver, or when the resolver fails or returns malformed legs,
// the answer is an honest unavailable or refusal with no invented
// legs, odds, or code. A leg is identified by market name,
// specifier, and outcome, never by a bookmaker internal id.

export function legIdentity(leg) {
  if (!leg || typeof leg !== 'object') return null;
  const market = String(leg.market ?? '').trim();
  const specifier = String(leg.specifier ?? '').trim();
  const outcome = String(leg.outcome ?? '').trim();
  if (!market || !outcome) return null;
  return `${market}|${specifier}|${outcome}`;
}

export function validateResolvedLegs(legs) {
  const problems = [];
  if (!Array.isArray(legs) || legs.length === 0) {
    return ['no legs were returned'];
  }
  legs.forEach((leg, index) => {
    if (!legIdentity(leg)) {
      problems.push(
        `leg ${index + 1} is missing its market name or outcome`);
    }
    if (!(typeof leg?.odds === 'number' && leg.odds > 1)) {
      problems.push(`leg ${index + 1} has no usable odds above 1`);
    }
    if (!String(leg?.match ?? '').trim()) {
      problems.push(`leg ${index + 1} does not name its match`);
    }
  });
  return problems;
}

export async function resolveGuestCode({ code, resolver } = {}) {
  const cleanCode = String(code ?? '').trim();
  if (!cleanCode) {
    return { status: 'refused', legs: null, verified: false,
      reason: 'No booking code was supplied.' };
  }
  if (typeof resolver !== 'function') {
    return { status: 'unavailable', legs: null, verified: false,
      reason: 'Live code resolution is not wired yet, so this code '
        + 'cannot be read from the bookmaker. Legs you type in '
        + 'yourself are labelled as supplied by you, not verified.' };
  }
  let legs;
  try {
    legs = await resolver(cleanCode);
  } catch {
    return { status: 'unavailable', legs: null, verified: false,
      reason: 'The bookmaker could not be reached to read this '
        + 'code, so nothing is shown rather than guessing.' };
  }
  const problems = validateResolvedLegs(legs);
  if (problems.length) {
    return { status: 'refused', legs: null, verified: false,
      reason: `The resolved code was not trusted: ${problems.join('; ')}.` };
  }
  return { status: 'resolved', legs, verified: true,
    reason: 'Legs were read live from the bookmaker and every leg '
      + 'carries its market name, specifier, outcome, and odds.' };
}

export function suppliedLegsLabel() {
  return 'These legs were supplied by you and have not been '
    + 'verified against a live booking code.';
}
