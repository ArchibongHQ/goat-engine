// Cost dashboard stub (P1-26): injected lines vs caps, no provider calls, labelled stub.
export function costDashboard(lines, { alert = () => {} } = {}) {
  if (!Array.isArray(lines)) throw new Error('lines must be an array');
  const out = lines.map((l) => {
    if (!l?.name || !Number.isFinite(l.spent) || l.spent < 0 ||
        !Number.isFinite(l.cap) || l.cap <= 0 || !/^[A-Z]{3}$/.test(l.currency ?? ''))
      throw new Error(`invalid cost line: ${JSON.stringify(l)}`);
    const pctOfCap = Math.round((l.spent / l.cap) * 1000) / 10;
    const status = pctOfCap >= 100 ? 'breach' : pctOfCap >= 80 ? 'warn' : 'ok';
    if (status === 'breach') { try { alert({ type: 'cost_cap_breach', name: l.name, pctOfCap }); } catch {} }
    return { name: l.name, spent: l.spent, cap: l.cap, currency: l.currency, pctOfCap, status };
  });
  return { stub: true, note: 'Stub: figures injected, no live provider billing yet.', lines: out };
}
