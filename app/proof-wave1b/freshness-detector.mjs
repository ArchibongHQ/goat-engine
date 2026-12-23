// PROD-028 freshness and placeholder detector.
//
// Reads any God Mode style record (nested panels with a state, a
// source and a freshness block) and names every place where healthy
// wording rests on stale, missing, unknown or placeholder evidence.
// The rule it enforces is the canonical one: missing or stale
// evidence reads unknown or stale, never green. This module only
// reports. It changes no product surface, so the owning lane can run
// it against a real record and fix what it names.

export const HEALTHY_STATES = Object.freeze([
  'passed', 'green', 'joined', 'lit', 'healthy', 'live', 'available',
]);
export const UNHEALTHY_STATES = Object.freeze([
  'failed', 'stale', 'missing', 'unknown', 'withheld', 'warning',
  'not_configured', 'not_permitted', 'dim',
]);
const PLACEHOLDER_WORDS = /\b(mock|placeholder|simulated|simulation|sample data|draft|planned|not[_ ]purchased|tbd|lorem|fake)\b/i;
// Fields that describe what a panel is. Notes are left out on
// purpose: an honest note can say "small samples are not proof"
// beside a joined panel without making the panel a placeholder.
const DESCRIBING_FIELDS = ['source', 'sentence', 'detail', 'label', 'title'];

export function detectFreshnessProblems(record, {
  maxAgeMinutes = 26 * 60,
} = {}) {
  const findings = [];
  const statesSeen = new Set();
  const walk = (node, path) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) {
      node.forEach((item, index) => walk(item, `${path}[${index}]`));
      return;
    }
    const state = typeof node.state === 'string'
      ? node.state.toLowerCase() : null;
    if (state) statesSeen.add(state);
    if (state && HEALTHY_STATES.includes(state)) {
      const freshness = node.freshness
        && typeof node.freshness === 'object' ? node.freshness : null;
      const freshnessState = typeof freshness?.state === 'string'
        ? freshness.state.toLowerCase() : null;
      if (freshnessState
        && ['stale', 'missing', 'unknown'].includes(freshnessState)) {
        findings.push({ path, problem: 'stale_or_missing_reads_healthy',
          state, freshnessState,
          detail: 'Healthy wording rests on stale, missing or unknown evidence.' });
      }
      if (freshness && typeof freshness.ageMinutes === 'number'
        && freshness.ageMinutes > maxAgeMinutes) {
        findings.push({ path, problem: 'age_exceeds_threshold',
          state, ageMinutes: freshness.ageMinutes, maxAgeMinutes,
          detail: 'Evidence is older than the freshness limit but reads healthy.' });
      }
      if (freshnessState === 'fresh'
        && (freshness.ageMinutes === null
          || freshness.ageMinutes === undefined)) {
        findings.push({ path, problem: 'fresh_without_age',
          state,
          detail: 'Freshness claims fresh with no age recorded, so freshness is unproven.' });
      }
      if (!freshness && typeof node.source === 'string' && node.source) {
        findings.push({ path, problem: 'freshness_not_recorded',
          state, source: node.source,
          detail: 'Panel names a source and reads healthy, but records no freshness.' });
      }
      for (const field of DESCRIBING_FIELDS) {
        const value = node[field];
        if (typeof value === 'string' && PLACEHOLDER_WORDS.test(value)) {
          findings.push({ path, problem: 'placeholder_reads_healthy',
            state, field, value: value.slice(0, 160),
            detail: 'Placeholder, draft, mock or planned wording reads healthy.' });
        }
      }
    }
    for (const [key, value] of Object.entries(node)) {
      if (key === 'freshness') continue;
      walk(value, path ? `${path}.${key}` : key);
    }
  };
  walk(record, '');
  const unhealthy = [...statesSeen]
    .filter((state) => UNHEALTHY_STATES.includes(state));
  const healthy = [...statesSeen]
    .filter((state) => HEALTHY_STATES.includes(state));
  // Green needs healthy evidence, no unhealthy state anywhere in the
  // record, and no detector finding. Anything else is not green.
  const verdict = findings.length || unhealthy.length
    ? 'not_green'
    : healthy.length ? 'green' : 'unknown';
  return { verdict, findings, statesSeen: [...statesSeen].sort() };
}
