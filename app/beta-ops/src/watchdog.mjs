// Board watchdog, semantic check (Q74 Q82). Pure function over a board
// snapshot so it can be drilled on localhost with synthetic boards and
// wired to the real bundle at deploy. It never sends anything itself:
// it returns the severity and reason, the caller routes the alert.
// Sev-2 message when the board is missing, stale, codeless or the
// ledger disagrees. Sev-3 digest note when the board is present but
// thin. OK only when every check passes.
export function boardWatchdog(snapshot, { now = new Date(), maxAgeHours = 26 } = {}) {
  const problems = [];
  if (!snapshot || typeof snapshot !== 'object') {
    return { ok: false, severity: 'sev2', problems: ['board snapshot missing'] };
  }
  const publishedAt = Date.parse(snapshot.publishedAt || '');
  if (!Number.isFinite(publishedAt)) problems.push('board publish time missing or unreadable');
  else if (publishedAt - new Date(now).getTime() > 5 * 60_000) {
    problems.push('board publish time is in the future');
  } else if ((new Date(now).getTime() - publishedAt) / 3_600_000 > maxAgeHours) {
    problems.push(`board stale: older than ${maxAgeHours}h`);
  }
  const codes = Array.isArray(snapshot.codes) ? snapshot.codes : [];
  if (codes.length === 0) problems.push('board carries no loadable codes');
  if (codes.some((c) => !c || typeof c.code !== 'string' || c.code.trim() === '')) {
    problems.push('board carries a blank code');
  }
  if (!snapshot.ledgerFingerprint) problems.push('pre-kickoff ledger fingerprint missing');
  else if (snapshot.ledgerFingerprint !== snapshot.bundleFingerprint) {
    problems.push('ledger fingerprint does not match bundle fingerprint');
  }
  if (problems.length > 0) return { ok: false, severity: 'sev2', problems };
  if (codes.length < 3) {
    return { ok: true, severity: 'sev3', problems: [`thin board: ${codes.length} code(s), shipped short, never padded`] };
  }
  return { ok: true, severity: 'ok', problems: [] };
}
