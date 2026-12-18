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
const LABELS = ['DONE', 'BUILT', 'BLOCKED', 'DROPPED'];
const ITEM_LINE = /^- (DONE|BUILT|BLOCKED|DROPPED|ONGOING|PENDING):\s*(.*)$/;
const NEAR_MISS = /^\s*-\s*(DONE|BUILT|BLOCKED|DROPPED|ONGOING|PENDING)\b/i;

export function parseChecklist(text = '') {
  const items = [];
  if (typeof text !== 'string') return items;
  let counted = 0;
  let built = 0;
  for (const line of text.split('\n')) {
    const m = line.match(ITEM_LINE);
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
    items.push(Object.freeze(item));
  }
  return items;
}

export function reconcileChecklist(
  text = '',
  expected = { DONE: 34, BUILT: 219, BLOCKED: 20, DROPPED: 1 },
) {
  const problems = [];
  if (typeof text !== 'string') problems.push('checklist text must be a string');
  const items = parseChecklist(text);
  const counts = { DONE: 0, BUILT: 0, BLOCKED: 0, DROPPED: 0 };
  for (const item of items) counts[item.label] += 1;
  // Expected counts fail closed: a missing, empty or malformed
  // expectation must never pass, and a label the caller omits is
  // expected to be zero, so extra items cannot hide behind a
  // partial expectation.
  const want = { DONE: 0, BUILT: 0, BLOCKED: 0, DROPPED: 0 };
  if (!expected || typeof expected !== 'object' || Array.isArray(expected)
      || Object.keys(expected).length === 0) {
    problems.push('expected counts must be a non-empty object');
  } else {
    const seenLabels = new Set();
    for (const [label, value] of Object.entries(expected)) {
      const key = ALIASES[label] || label;
      if (!LABELS.includes(key)) {
        problems.push(`unknown expected label ${label}`);
        continue;
      }
      if (!Number.isInteger(value) || value < 0) {
        problems.push(`expected ${key} count must be a non-negative integer`);
        continue;
      }
      if (seenLabels.has(key) && want[key] !== value) {
        problems.push(`conflicting expected ${key} counts ${want[key]} and ${value}`);
        continue;
      }
      seenLabels.add(key);
      want[key] = value;
    }
  }
  for (const key of LABELS) {
    if (counts[key] !== want[key]) {
      problems.push(`${key} count ${counts[key]} != expected ${want[key]}`);
    }
  }
  if (typeof text === 'string') {
    text.split('\n').forEach((line, i) => {
      if (!ITEM_LINE.test(line) && NEAR_MISS.test(line)) {
        problems.push(`malformed checklist line ${i + 1}: ${line.trim().slice(0, 80)}`);
      }
    });
  }
  const titles = new Set();
  for (const item of items) {
    if (!item.title) {
      problems.push(`empty title on ${item.label} item ${item.fileOrder}`);
      continue;
    }
    const norm = item.title.toLowerCase().replace(/\s+/g, ' ');
    if (titles.has(norm)) problems.push(`duplicate title: ${item.title.slice(0, 80)}`);
    titles.add(norm);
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
  if (!Array.isArray(items)) throw new Error('items must be an array');
  if (!Array.isArray(ongoingNumbers)) throw new Error('numbers must be an array');
  const byOngoing = new Map();
  for (const item of items) {
    if (!item || typeof item !== 'object') throw new Error('items must be objects');
    if (item.ongoing === null || item.ongoing === undefined) continue;
    if (!Number.isInteger(item.ongoing) || item.ongoing < 1) {
      throw new Error(`bad BUILT item number ${item.ongoing}`);
    }
    if (byOngoing.has(item.ongoing)) {
      throw new Error(`duplicate BUILT item number ${item.ongoing}`);
    }
    byOngoing.set(item.ongoing, item);
  }
  return ongoingNumbers.map((n) => {
    const item = byOngoing.get(n);
    if (!item) throw new Error(`no BUILT item numbered ${n}`);
    return { ongoing: n, built: n, overall: item.overall, title: item.title };
  });
}
