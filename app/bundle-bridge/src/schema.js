// P1-21 Bundle schema + allowlist — single source of truth.
// Engine internals absent by construction: any non-allowlisted field rejects.
// Reviewer-hardened: required fields, types, ranges, references validated.
export class AllowlistError extends Error {
  constructor(paths) { super(`allowlist violation: ${paths.join(', ')}`); this.paths = paths; }
}
export const SCHEMA_VERSION = 1;
const ALLOW = {
  root: ['schemaVersion','generatedAt','validForDate','fixtures','selections','slips','reports','scorecard'],
  fixtures: ['id','home','away','league','kickoff'],
  selections: ['fixtureId','market','pick','odds','confidence','rationale','labels'],
  slips: ['name','code','totalOdds','legs'],
  legs: ['fixtureId','pick'],
  reports: ['title','body'],
  scorecard: ['settled','hits'],
};
const isStr = v => typeof v === 'string' && v.trim().length > 0;
const isNum = v => typeof v === 'number' && Number.isFinite(v);
function check(obj, allowed, path, bad) {
  if (obj === null || typeof obj !== 'object' || Array.isArray(obj)) { bad.push(path || '(root)'); return false; }
  for (const k of Object.keys(obj)) if (!allowed.includes(k)) bad.push(path ? `${path}.${k}` : k);
  for (const k of allowed) if (!(k in obj)) bad.push(path ? `${path}.${k}` : k);
  return true;
}
export function validateBundle(b) {
  const bad = [];
  if (!check(b, ALLOW.root, '', bad)) throw new AllowlistError(bad);
  if (b.schemaVersion !== SCHEMA_VERSION) bad.push(`schemaVersion=${b.schemaVersion}`);
  if (!isStr(b.generatedAt) || Number.isNaN(Date.parse(b.generatedAt))) bad.push('generatedAt');
  if (!isStr(b.validForDate) || !/^\d{4}-\d{2}-\d{2}$/.test(b.validForDate) ||
      Number.isNaN(Date.parse(b.validForDate)) ||
      new Date(b.validForDate).toISOString().slice(0,10) !== b.validForDate) bad.push('validForDate');
  const fixtureIds = new Set();
  if (!Array.isArray(b.fixtures) || b.fixtures.length === 0) bad.push('fixtures');
  else b.fixtures.forEach((f, i) => {
    if (!check(f, ALLOW.fixtures, `fixtures[${i}]`, bad)) return;
    for (const k of ['id','home','away','league']) if (!isStr(f[k])) bad.push(`fixtures[${i}].${k}`);
    if (!isStr(f.kickoff) || Number.isNaN(Date.parse(f.kickoff))) bad.push(`fixtures[${i}].kickoff`);
    if (isStr(f.id)) { if (fixtureIds.has(f.id)) bad.push(`fixtures[${i}].id duplicate`); fixtureIds.add(f.id); }
  });
  if (!Array.isArray(b.selections) || b.selections.length === 0) bad.push('selections');
  else b.selections.forEach((s, i) => {
    if (!check(s, ALLOW.selections, `selections[${i}]`, bad)) return;
    for (const k of ['fixtureId','market','pick','rationale']) if (!isStr(s[k])) bad.push(`selections[${i}].${k}`);
    if (isStr(s.fixtureId) && fixtureIds.size && !fixtureIds.has(s.fixtureId)) bad.push(`selections[${i}].fixtureId unknown`);
    if (!isNum(s.odds) || s.odds <= 1) bad.push(`selections[${i}].odds`);
    if (!isNum(s.confidence) || s.confidence < 0 || s.confidence > 1) bad.push(`selections[${i}].confidence`);
    if (!Array.isArray(s.labels) || !s.labels.every(isStr)) bad.push(`selections[${i}].labels`);
  });
  if (!Array.isArray(b.slips)) bad.push('slips');
  else b.slips.forEach((s, i) => {
    if (!check(s, ALLOW.slips, `slips[${i}]`, bad)) return;
    for (const k of ['name','code']) if (!isStr(s[k])) bad.push(`slips[${i}].${k}`);
    if (!isNum(s.totalOdds) || s.totalOdds <= 1) bad.push(`slips[${i}].totalOdds`);
    if (!Array.isArray(s.legs) || s.legs.length === 0) bad.push(`slips[${i}].legs`);
    else s.legs.forEach((l, j) => {
      if (!check(l, ALLOW.legs, `slips[${i}].legs[${j}]`, bad)) return;
      for (const k of ['fixtureId','pick']) if (!isStr(l[k])) bad.push(`slips[${i}].legs[${j}].${k}`);
      if (isStr(l.fixtureId) && fixtureIds.size && !fixtureIds.has(l.fixtureId)) bad.push(`slips[${i}].legs[${j}].fixtureId unknown`);
    });
  });
  if (!Array.isArray(b.reports)) bad.push('reports');
  else b.reports.forEach((r, i) => {
    if (!check(r, ALLOW.reports, `reports[${i}]`, bad)) return;
    for (const k of ['title','body']) if (!isStr(r[k])) bad.push(`reports[${i}].${k}`);
  });
  if (check(b.scorecard, ALLOW.scorecard, 'scorecard', bad)) {
    for (const k of ['settled','hits'])
      if (!Number.isInteger(b.scorecard[k]) || b.scorecard[k] < 0) bad.push(`scorecard.${k}`);
    if (Number.isInteger(b.scorecard.settled) && Number.isInteger(b.scorecard.hits) &&
        b.scorecard.hits > b.scorecard.settled) bad.push('scorecard.hits>settled');
  }
  if (bad.length) throw new AllowlistError([...new Set(bad)]);
  return b;
}
export function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`;
  if (value && typeof value === 'object')
    return `{${Object.keys(value).sort().map(k => `${JSON.stringify(k)}:${canonicalJson(value[k])}`).join(',')}}`;
  return JSON.stringify(value);
}
