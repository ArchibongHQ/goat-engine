// Telegram adapter: same service as web, plain-text rendering.
// Billing-before-LLM gate stays in bot/; this only reads verified bundle data.
export async function handleTelegramCommand(api, text, auth) {
  const name = String(text || '').trim().split(/\s+/)[0].replace(/^\//, '').split('@')[0].toLowerCase();
  if (name !== 'today' && name !== 'slips') return 'Unknown command. Try /help.';
  if (!auth?.userId) return 'Please sign in first.';
  const r = name === 'today' ? api.today(auth) : api.slips(auth);
  if (r.error) return 'Analysis is unavailable right now. Nothing invented — try again shortly.';
  const stale = r.freshness?.userMessage ? `${r.freshness.userMessage}\n` : '';
  if (name === 'slips')
    return stale + (r.slips.map(s => `${s.name}: ${s.code} @${s.totalOdds}`).join('\n') || 'No slips today.');
  const byFixture = new Map(r.selections.map(s => [s.fixtureId, s]));
  return stale + r.fixtures.map(f => {
    const s = byFixture.get(f.id);
    return `${f.home} v ${f.away} (${f.league})` + (s ? `\n  ${s.market}: ${s.pick} @${s.odds}` : '');
  }).join('\n');
}
