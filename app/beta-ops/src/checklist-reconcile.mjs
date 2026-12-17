// Checklist numbering reconcile. The labelled checklist numbers items
// 1..274 in file order. The blocker report numbers only the ONGOING
// items 1..215 in file order. Same item, two numbers. This module maps
// one to the other and refuses duplicates, gaps and label drift, so no
// item is marked DONE against the wrong number.
export function parseChecklist(text = '') {
  const items = [];
  for (const line of String(text).split('\n')) {
    const m = line.match(/^- (DONE|ONGOING|PENDING):\s*(.*)$/);
    if (m) items.push({ overall: items.length + 1, label: m[1], title: m[2].trim() });
  }
  let ongoing = 0;
  for (const item of items) item.ongoing = item.label === 'ONGOING' ? ++ongoing : null;
  return items;
}

export function reconcileChecklist(text = '', expected = { DONE: 30, ONGOING: 215, PENDING: 29 }) {
  const items = parseChecklist(text);
  const counts = { DONE: 0, ONGOING: 0, PENDING: 0 };
  for (const item of items) counts[item.label] += 1;
  const problems = [];
  for (const [label, want] of Object.entries(expected)) {
    if (counts[label] !== want) problems.push(`${label} count ${counts[label]} != expected ${want}`);
  }
  const seen = new Set();
  for (const item of items) {
    if (item.ongoing === null) continue;
    if (seen.has(item.ongoing)) problems.push(`duplicate ongoing number ${item.ongoing}`);
    seen.add(item.ongoing);
  }
  for (let n = 1; n <= counts.ONGOING; n += 1) {
    if (!seen.has(n)) problems.push(`missing ongoing number ${n}`);
  }
  return { ok: problems.length === 0, total: items.length, counts, problems, items };
}

// Map blocker-report numbers (ONGOING ordinal) to overall numbers.
export function mapOngoingNumbers(items, ongoingNumbers) {
  const byOngoing = new Map(items.filter((i) => i.ongoing !== null).map((i) => [i.ongoing, i]));
  return ongoingNumbers.map((n) => {
    const item = byOngoing.get(n);
    if (!item) throw new Error(`no ONGOING item numbered ${n}`);
    return { ongoing: n, overall: item.overall, title: item.title };
  });
}
