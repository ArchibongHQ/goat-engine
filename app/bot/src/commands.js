// Command handlers. With a parity snapshot (same account, plan, quota,
// slips and history as the web dashboard) they render real data.
// Without one they stay honest: link first, nothing invented.
import { parseConvertCommand, formatConvertReply, convertUsage }
  from '../../conversion/src/telegram-convert.js';

export const COMMANDS = {
  start: async () =>
    'Welcome to GOAT AI — your AI-powered football analysis butler. ' +
    'Analysis, editing, conversion and booking-code help, evidence-driven and data-backed. ' +
    '18+ only. Analysis is not a promise of winnings. The bot is in beta setup and not live yet. Try /help.',
  help: async () =>
    'Commands: /today (daily analysis), /slips (your slips), /convert (booking-code conversion), ' +
    '/account (plan and quota), /support (help). 18+ only.',
  today: async (ctx = {}) => ctx.parity
    ? `Board ${ctx.parity.reports.date}: ${ctx.parity.reports.counts.fixtures} fixtures, ${ctx.parity.reports.counts.selections} selections. 18+. Analysis is not a promise of winnings.`
    : 'Link your account first: open the web dashboard, get a Telegram link code, then send /link CODE. No picks shown until linked.',
  slips: async (ctx = {}) => ctx.parity
    ? (ctx.parity.slips.filter((s) => s.code).map((s) => `${s.name}: ${s.code} (${s.legs} legs @ ${s.combinedOdds})`).join('\n') || 'No booked slip codes for your tier today. Empty stays empty.')
    : 'Link your account first to see your slip codes here. Same codes as the web dashboard once linked.',
  // CP-05: the linked dispatch owns quota and entitlement. This
  // skeleton only runs a converter a caller injected with that
  // gating already done; without one it shows the format and the
  // link step, and converts nothing.
  convert: async (ctx = {}) => {
    const parsed = parseConvertCommand(ctx.text || '/convert');
    if (!parsed.ok) return `${convertUsage()}\nNo conversion quota was used.`;
    if (!ctx.converter) {
      return 'Link your account first: open the web dashboard, get a Telegram link code, '
        + 'then send /link CODE. Conversion runs on the linked bot so your plan quota '
        + 'is the same as web. No conversion quota was used.';
    }
    const result = await ctx.converter({ target: parsed.target, legs: parsed.legs, userId: ctx.userId });
    return formatConvertReply(result);
  },
  account: async (ctx = {}) => ctx.parity
    ? `Plan: ${ctx.parity.subscription.displayName} (${ctx.parity.subscription.tier}). Queries today: ${ctx.parity.subscription.meters.queries.used} of ${ctx.parity.subscription.meters.queries.limit}. Conversions today: ${ctx.parity.subscription.meters.conversions.used} of ${ctx.parity.subscription.meters.conversions.limit}. Same plan and quota as the web dashboard.`
    : 'Not linked yet. Open the web dashboard, get a Telegram link code, then send /link CODE. No payment is taken here.',
  support: async () =>
    'Support is in beta setup. Response windows when live: instant acknowledgement for all plans; ' +
    'Òdógwú instant, Ọbọñg Owo within 4 hours. JJC and Free Trial have no support.',
};

export async function dispatchCommand(text, ctx = {}) {
  const name = String(text || '').trim().split(/\s+/)[0].replace(/^\//, '').split('@')[0].toLowerCase();
  const handler = COMMANDS[name];
  if (!handler) return 'Unknown command. Try /help.';
  return handler({ ...ctx, text: String(text || '') });
}
