// PROD-013: a conversion route counts as live only with proof.
// Proof means a saved real code fixture for the pair, the converted
// code loaded back and verified by leg identity, skipped legs named
// with reasons, and a check date fresh enough to trust. Until then
// the route is refused in plain words and the public count says
// zero, because zero live routes are proven today.

export const PROOF_MAX_AGE_DAYS = 30;

export function assessConversionRoute(route, { today } = {}) {
  const reasons = [];
  const pair = route?.pair || 'unnamed pair';
  const proof = route?.proof;
  if (!proof || typeof proof !== 'object') {
    reasons.push(
      `No live proof is saved for ${pair}, so this route is not offered.`);
    return { pair, proven: false, reasons };
  }
  if (!proof.fixtureId) {
    reasons.push(`No saved real code fixture is named for ${pair}.`);
  }
  if (proof.loadVerified !== true) {
    reasons.push(
      `The converted code for ${pair} was not loaded back and verified.`);
  }
  if (!(Number.isInteger(proof.legsChecked) && proof.legsChecked > 0)) {
    reasons.push(`No converted legs were checked for ${pair}.`);
  }
  if (!Array.isArray(proof.skippedReasons)) {
    reasons.push(
      `Skipped legs for ${pair} have no recorded reasons, so a `
      + 'conversion could drop games silently.');
  }
  const checked = Date.parse(`${proof.checkedAt}T00:00:00Z`);
  const now = Date.parse(`${today}T00:00:00Z`);
  if (!Number.isFinite(checked) || !Number.isFinite(now)) {
    reasons.push(`The proof date for ${pair} is missing or unreadable.`);
  } else if ((now - checked) / 86400000 > PROOF_MAX_AGE_DAYS) {
    reasons.push(
      `The proof for ${pair} is older than ${PROOF_MAX_AGE_DAYS} days, `
      + 'so it must be checked again before the route is offered.');
  }
  return { pair, proven: reasons.length === 0, reasons };
}

export function publicRouteClaim(routes, { today } = {}) {
  const assessed = (Array.isArray(routes) ? routes : [])
    .map((route) => assessConversionRoute(route, { today }));
  const proven = assessed.filter((r) => r.proven);
  return {
    provenCount: proven.length,
    provenPairs: proven.map((r) => r.pair),
    refused: assessed.filter((r) => !r.proven),
    wording: proven.length === 0
      ? 'Zero live conversion routes are proven yet, so no route is offered.'
      : `${proven.length} live conversion route(s) proven: `
        + proven.map((r) => r.pair).join(', ') + '.',
  };
}
