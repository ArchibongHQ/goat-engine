// Checklist numbering reconcile. The labelled checklist numbers counted
// items in file order. The blocker report numbers only the BUILT items
// (old label ONGOING) in file order. Same item, two numbers. This module
// maps one to the other and refuses duplicates, gaps and label drift, so
// no item is marked DONE against the wrong number.
//
// Labels since the 17 Dec 2026 recount: DONE, BUILT, BLOCKED, DROPPED.
// Old labels ONGOING and PENDING still parse, as BUILT and BLOCKED, so
// older reports reconcile against the same numbering. DROPPED items are
// not counted in the total and carry no overall number: R22 was dropped
// by owner decision on 17 Dec 2026, total 273, DONE 34, BUILT 219,
// BLOCKED 20, DROPPED 1.
const ALIASES = { ONGOING: 'BUILT', PENDING: 'BLOCKED' };

export function parseChecklist(text = '') {
  const items = [];
  let counted = 0;
  let built = 0;
  for (const line of String(text).split('\n')) {
    const m = line.match(/^- (DONE|BUILT|BLOCKED|DROPPED|ONGOING|PENDING):\s*(.*)$/);
    if (!m) continue;
    const label = ALIASES[m[1]] || m[1];
    const item = {
      fileOrder: items.length + 1,
      overall: label === 'DROPPED' ? null : ++counted,
      label,
      title: m[2].trim(),
      ongoing: label === 'BUILT' ? ++built : null,
    };
    item.built = item.ongoing;
    items.push(item);
  }
  return items;
}

export function reconcileChecklist(
  text = '',
  expected = { DONE: 34, BUILT: 219, BLOCKED: 20, DROPPED: 1 },
) {
  const items = parseChecklist(text);
  const counts = { DONE: 0, BUILT: 0, BLOCKED: 0, DROPPED: 0 };
  for (const item of items) counts[item.label] += 1;
  const problems = [];
  for (const [label, want] of Object.entries(expected)) {
    const key = ALIASES[label] || label;
    if (counts[key] !== want) {
      problems.push(`${key} count ${counts[key]} != expected ${want}`);
    }
  }
  const seen = new Set();
  for (const item of items) {
    if (item.ongoing === null) continue;
    if (seen.has(item.ongoing)) problems.push(`duplicate built number ${item.ongoing}`);
    seen.add(item.ongoing);
  }
  for (let n = 1; n <= counts.BUILT; n += 1) {
    if (!seen.has(n)) problems.push(`missing built number ${n}`);
  }
  const total = counts.DONE + counts.BUILT + counts.BLOCKED;
  return { ok: problems.length === 0, total, counts, problems, items };
}

// Map blocker-report numbers (BUILT ordinal, old ONGOING ordinal) to
// overall numbers.
export function mapOngoingNumbers(items, ongoingNumbers) {
  const byOngoing = new Map(items.filter((i) => i.ongoing !== null).map((i) => [i.ongoing, i]));
  return ongoingNumbers.map((n) => {
    const item = byOngoing.get(n);
    if (!item) throw new Error(`no BUILT item numbered ${n}`);
    return { ongoing: n, built: n, overall: item.overall, title: item.title };
  });
}
