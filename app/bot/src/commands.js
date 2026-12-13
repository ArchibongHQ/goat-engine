// Command handlers (stub). Honest placeholders only: no invented picks,
// codes, wins or users. Real data arrives via the signed bundle consumer
// in a later phase; payments/launch remain gated.
export const COMMANDS = {
  start: async () =>
    'Welcome to GOAT AI — your AI-powered football analysis butler. ' +
    'Analysis, editing, conversion and booking-code help, evidence-driven and data-backed. ' +
    '18+ only. Analysis is not a promise of winnings. The bot is in beta setup and not live yet. Try /help.',
  help: async () =>
    'Commands: /today (daily analysis), /slips (your slips), /convert (booking-code conversion), ' +
    '/account (plan and quota), /support (help). 18+ only.',
  today: async () =>
    'Daily analysis is not live on Telegram yet (beta setup). No picks to show — nothing invented.',
  slips: async () => 'Slips are not live yet (beta setup).',
  convert: async () =>
    'Booking-code conversion is not live yet (beta setup). When live, conversion quota is charged on any attempt, including failed or partial — shown before you confirm.',
  account: async () => 'Account and plans are not live yet (beta setup). No payment is taken here.',
  support: async () =>
    'Support is in beta setup. Response windows when live: instant acknowledgement for all plans; ' +
    'Òdógwú instant, Ọbọñg Owo within 4 hours, JJC within 24 hours.',
};

export async function dispatchCommand(text, ctx = {}) {
  const name = String(text || '').trim().split(/\s+/)[0].replace(/^\//, '').split('@')[0].toLowerCase();
  const handler = COMMANDS[name];
  if (!handler) return 'Unknown command. Try /help.';
  return handler(ctx);
}
