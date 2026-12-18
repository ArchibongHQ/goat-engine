// BG-05 bonus real value calculator. The user supplies the bonus
// terms as stated by the bookie. Nothing is fetched from a bookmaker
// and nothing is stored.
//
// Method, stated plainly so anyone can check it: clearing a bonus
// means betting the wagering turnover. Every naira bet at bookmaker
// prices loses the margin on average, so the expected cost of
// clearing is turnover times margin. Real value is the bonus minus
// that expected cost. It is an estimate, not a promise: one run can
// finish well above or below it. The margin is supplied by the user
// or, when they do not know it, an assumed 5 percent, labelled as
// assumed in every line that uses it.

const LABEL = 'Terms as supplied by you, not verified here. '
  + 'Real value is an estimate from the method shown, not a promise. '
  + 'Read the bookie terms before you deposit. Analysis only. '
  + 'Picks can lose. 18+';

const round2 = (n) => Math.round(n * 100) / 100;
const fmt = (n) => n.toLocaleString('en-US',
  { minimumFractionDigits: Number.isInteger(n) ? 0 : 2,
    maximumFractionDigits: 2 });

function num(v, min, max) {
  return typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max;
}

export function bonusRealValue(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'terms_required' };
  }
  const { bonusNaira, depositNaira, wageringMultiple, wageringBase,
    minOdds, maxStakeNaira, expiryDays } = input;
  if (!num(bonusNaira, 1, 100000000)) {
    return { ok: false, reason: 'bonus_invalid' };
  }
  if (!num(wageringMultiple, 0.1, 100)) {
    return { ok: false, reason: 'wagering_multiple_invalid' };
  }
  if (!['bonus', 'deposit-plus-bonus'].includes(wageringBase)) {
    return { ok: false, reason: 'wagering_base_invalid' };
  }
  if (wageringBase === 'deposit-plus-bonus'
      && !num(depositNaira, 1, 100000000)) {
    return { ok: false, reason: 'deposit_required' };
  }
  if (depositNaira !== undefined && !num(depositNaira, 0, 100000000)) {
    return { ok: false, reason: 'deposit_invalid' };
  }
  if (!num(minOdds, 1.01, 100)) {
    return { ok: false, reason: 'min_odds_invalid' };
  }
  if (maxStakeNaira !== undefined && !num(maxStakeNaira, 1, 100000000)) {
    return { ok: false, reason: 'max_stake_invalid' };
  }
  if (expiryDays !== undefined
      && (!Number.isInteger(expiryDays) || expiryDays < 1 || expiryDays > 365)) {
    return { ok: false, reason: 'expiry_invalid' };
  }
  const marginAssumed = input.marginPct === undefined;
  const marginPct = marginAssumed ? 5 : input.marginPct;
  if (!num(marginPct, 0.1, 50)) {
    return { ok: false, reason: 'margin_invalid' };
  }

  const baseNaira = wageringBase === 'bonus'
    ? bonusNaira : bonusNaira + depositNaira;
  const turnoverNaira = round2(baseNaira * wageringMultiple);
  const expectedClearingCostNaira = round2(turnoverNaira * marginPct / 100);
  const realValueNaira = round2(bonusNaira - expectedClearingCostNaira);
  const breakEvenWinRatePct = round2(100 / minOdds);
  const minBetsAtStakeCap = maxStakeNaira
    ? Math.ceil(turnoverNaira / maxStakeNaira) : null;
  const turnoverPerDayNaira = expiryDays
    ? round2(turnoverNaira / expiryDays) : null;

  const cuts = [
    `Wagering: you must bet ${fmt(turnoverNaira)} naira in total `
      + `(${wageringMultiple} times the `
      + `${wageringBase === 'bonus' ? 'bonus' : 'deposit plus bonus'}). `
      + 'That turnover is where the value leaks away.',
    `Minimum odds ${minOdds}: every clearing bet must be at ${minOdds} `
      + `or longer, a break even win rate of ${breakEvenWinRatePct} percent `
      + 'on each bet. Short safe bets do not count.',
  ];
  if (maxStakeNaira) {
    cuts.push(`Stake cap ${fmt(maxStakeNaira)} naira: clearing takes at `
      + `least ${minBetsAtStakeCap} bets at the cap. More bets, more `
      + 'margin paid.');
  }
  if (expiryDays) {
    cuts.push(`Expiry ${expiryDays} days: about `
      + `${fmt(turnoverPerDayNaira)} naira of turnover a day, every day, `
      + 'or the bonus and its winnings can be taken back.');
  }

  const lines = [
    `Bonus: ${fmt(bonusNaira)} naira.`,
    `Turnover to clear: ${fmt(turnoverNaira)} naira.`,
    `Expected cost of clearing at `
      + `${marginAssumed ? 'an assumed ' : 'a supplied '}${marginPct} `
      + `percent margin: about ${fmt(expectedClearingCostNaira)} naira.`,
    realValueNaira < 0
      ? `Real value: about ${fmt(realValueNaira)} naira. On these terms `
        + 'the bonus is worth less than nothing: clearing it costs more '
        + 'on average than the bonus pays.'
      : `Real value: about ${fmt(realValueNaira)} naira, not `
        + `${fmt(bonusNaira)}.`,
    'Terms that cut the value:',
    ...cuts.map((c) => `- ${c}`),
    'This is an estimate from the method above. Your own run can '
      + 'finish above or below it.',
  ];

  return { ok: true, bonusNaira, depositNaira: depositNaira ?? null,
    wageringMultiple, wageringBase, minOdds,
    maxStakeNaira: maxStakeNaira ?? null, expiryDays: expiryDays ?? null,
    marginPct, marginAssumed, turnoverNaira, expectedClearingCostNaira,
    realValueNaira, breakEvenWinRatePct, minBetsAtStakeCap,
    turnoverPerDayNaira, cuts, lines, label: LABEL };
}
