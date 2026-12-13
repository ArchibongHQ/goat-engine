// Equivalent-market mapping table (local framework stub).
// Conversion only ever maps to an exact or equivalent market, always
// flagged. A market with no equivalent is refused, never substituted.

const EQUIVALENCE = new Set(['exact', 'equivalent', 'none']);

export function createMappingTable({ version, entries }) {
  if (!Number.isInteger(version) || version < 1) throw new Error('mapping table version must be a positive integer');
  if (!Array.isArray(entries)) throw new Error('mapping entries must be an array');
  const index = new Map();
  for (const e of entries) {
    for (const field of ['sourceBookmaker', 'targetBookmaker', 'sourceMarket', 'targetMarket']) {
      if (typeof e[field] !== 'string' || !e[field]) throw new Error(`mapping entry missing ${field}`);
    }
    if (!EQUIVALENCE.has(e.equivalence)) throw new Error(`invalid equivalence: ${e.equivalence}`);
    if (!Array.isArray(e.flags)) throw new Error('mapping entry flags must be an array');
    const key = `${e.sourceBookmaker}->${e.targetBookmaker}:${e.sourceMarket}`;
    if (index.has(key)) throw new Error(`duplicate mapping entry: ${key}`);
    index.set(key, Object.freeze({ ...e, flags: Object.freeze([...e.flags]) }));
  }
  return Object.freeze({ version, index });
}

export function lookupMapping(table, sourceBookmaker, targetBookmaker, sourceMarket) {
  const entry = table.index.get(`${sourceBookmaker}->${targetBookmaker}:${sourceMarket}`);
  if (!entry) return { ok: false, reason: 'no-mapping', flags: ['no-equivalent-market'] };
  if (entry.equivalence === 'none') {
    return { ok: false, reason: 'not-equivalent', flags: [...new Set(['not-equivalent', ...entry.flags])] };
  }
  const flags = [...entry.flags];
  if (entry.equivalence === 'equivalent') flags.push('equivalent-market');
  return { ok: true, targetMarket: entry.targetMarket, equivalence: entry.equivalence, flags: [...new Set(flags)] };
}
