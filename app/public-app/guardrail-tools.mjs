// BG-06 tilt warning and BG-01 bankroll guardrail. The guest checks
// use numbers the user supplies in the request and store nothing.
// The signed-in ledger check below builds its inputs from the own
// subscriber ledger and the saved limits instead, so the caller
// cannot type a clean history. No bookmaker is called either way.
// They warn and suggest a pause. They never hold money and never
// place a bet.
//
// Triggers, stated plainly so anyone can check them:
// - Tilt: planned stake at least twice the usual unit after a
//   settled loss, or a planned stake above the last losing stake
//   during a losing run. The usual unit is supplied, or taken as
//   the median of the recent stakes supplied.
// - Guardrail: unit size is a percent of the bankroll, the daily
//   loss limit is a percent of the bankroll, and a losing run of
//   three or more prompts a cool off. Defaults are labelled assumed.

const LABEL = 'Numbers as supplied by you, not verified here and not '
  + 'stored. This check only warns. It never holds money and never '
  + 'places a bet. Analysis only. Picks can lose. 18+';
export const LEDGER_LABEL = 'Built from your own ledger entries and '
  + 'your saved limits. Ledger entries are self-reported by you and '
  + 'not verified with any bookmaker. This check only warns. It '
  + 'never holds money and never places a bet. Analysis only. '
  + 'Picks can lose. 18+';

const round2 = (n) => Math.round(n * 100) / 100;
const fmt = (n) => n.toLocaleString('en-US',
  { minimumFractionDigits: Number.isInteger(n) ? 0 : 2,
    maximumFractionDigits: 2 });
const num = (v, min, max) =>
  typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max;
const plainObject = (v) =>
  v && typeof v === 'object' && !Array.isArray(v);

export function tiltCheck(input = {}, { source = 'supplied' } = {}) {
  if (!plainObject(input)) return { ok: false, reason: 'input_required' };
  const { usualUnitNaira, plannedStakeNaira, recent = [] } = input;
  if (!num(plannedStakeNaira, 1, 100000000)) {
    return { ok: false, reason: 'planned_stake_invalid' };
  }
  if (usualUnitNaira !== undefined && !num(usualUnitNaira, 1, 100000000)) {
    return { ok: false, reason: 'usual_unit_invalid' };
  }
  if (!Array.isArray(recent) || recent.length > 50) {
    return { ok: false, reason: 'recent_invalid' };
  }
  for (const bet of recent) {
    if (!plainObject(bet)
        || Object.keys(bet).some((k) => !['stakeNaira', 'result'].includes(k))
        || !num(bet.stakeNaira, 1, 100000000)
        || !['won', 'lost', 'pending'].includes(bet.result)) {
      return { ok: false, reason: 'recent_bet_invalid' };
    }
  }
  let unitNaira = usualUnitNaira;
  let unitSource = 'supplied';
  if (unitNaira === undefined) {
    if (!recent.length) return { ok: false, reason: 'usual_unit_required' };
    const stakes = recent.map((b) => b.stakeNaira).sort((a, b) => a - b);
    const mid = Math.floor(stakes.length / 2);
    unitNaira = stakes.length % 2
      ? stakes[mid] : round2((stakes[mid - 1] + stakes[mid]) / 2);
    unitSource = 'median of recent stakes supplied';
  }

  const settled = recent.filter((b) => b.result !== 'pending');
  const last = settled[settled.length - 1] || null;
  let losingRun = 0;
  for (let i = settled.length - 1; i >= 0 && settled[i].result === 'lost'; i--) {
    losingRun++;
  }
  const multiple = round2(plannedStakeNaira / unitNaira);
  const stakeJump = multiple >= 2;
  const afterLoss = Boolean(last && last.result === 'lost');
  const chasing = afterLoss && plannedStakeNaira > last.stakeNaira;

  const reasons = [];
  if (stakeJump && afterLoss) {
    reasons.push(`Planned stake ${fmt(plannedStakeNaira)} naira is `
      + `${multiple} times your usual unit of ${fmt(unitNaira)} naira, `
      + 'straight after a settled loss.');
  } else if (stakeJump) {
    reasons.push(`Planned stake ${fmt(plannedStakeNaira)} naira is `
      + `${multiple} times your usual unit of ${fmt(unitNaira)} naira.`);
  }
  if (chasing) {
    reasons.push(`It is also above your last losing stake of `
      + `${fmt(last.stakeNaira)} naira, which is how chasing a loss `
      + 'usually starts.');
  }
  if (losingRun >= 3) {
    reasons.push(source === 'ledger'
      ? `Your ledger shows a losing run of ${losingRun} in a row.`
      : `You supplied a losing run of ${losingRun} in a row.`);
  }

  const level = (stakeJump && afterLoss) || (chasing && losingRun >= 3)
    ? 'tilt-warning'
    : (stakeJump || chasing || losingRun >= 3) ? 'watch' : 'none';
  const pausePrompt = level !== 'none';
  const lines = level === 'none'
    ? [`Planned stake ${fmt(plannedStakeNaira)} naira is ${multiple} `
        + `times your usual unit of ${fmt(unitNaira)} naira. `
        + (source === 'ledger'
          ? 'No tilt warning on your ledger history.'
          : 'No tilt warning on the numbers supplied.')]
    : [...reasons,
      'Pause before booking. A bigger stake does not make the next '
        + 'pick more likely to win, it only makes the loss bigger. '
        + 'Wait, or drop back to your usual unit.'];

  return { ok: true, level, pausePrompt, plannedStakeNaira,
    usualUnitNaira: unitNaira, unitSource,
    plannedMultipleOfUnit: multiple, losingRun,
    lastResult: last ? last.result : null, reasons, lines,
    label: source === 'ledger' ? LEDGER_LABEL : LABEL };
}

export function bankrollGuardrail(input = {}, { source = 'supplied' } = {}) {
  if (!plainObject(input)) return { ok: false, reason: 'input_required' };
  const { bankrollNaira, todayLossNaira = 0, losingRun = 0,
    plannedStakeNaira } = input;
  if (!num(bankrollNaira, 1, 1000000000)) {
    return { ok: false, reason: 'bankroll_invalid' };
  }
  const unitAssumed = input.unitPct === undefined;
  const unitPct = unitAssumed ? 1 : input.unitPct;
  if (!num(unitPct, 0.1, 10)) return { ok: false, reason: 'unit_pct_invalid' };
  const limitAssumed = input.dailyLossLimitPct === undefined;
  const dailyLossLimitPct = limitAssumed ? 5 : input.dailyLossLimitPct;
  if (!num(dailyLossLimitPct, 0.1, 100)) {
    return { ok: false, reason: 'daily_loss_limit_invalid' };
  }
  if (!num(todayLossNaira, 0, 1000000000)) {
    return { ok: false, reason: 'today_loss_invalid' };
  }
  if (!Number.isInteger(losingRun) || losingRun < 0 || losingRun > 1000) {
    return { ok: false, reason: 'losing_run_invalid' };
  }
  if (plannedStakeNaira !== undefined
      && !num(plannedStakeNaira, 1, 100000000)) {
    return { ok: false, reason: 'planned_stake_invalid' };
  }

  const unitNaira = round2(bankrollNaira * unitPct / 100);
  const dailyLossLimitNaira = round2(bankrollNaira * dailyLossLimitPct / 100);
  const remainingLossRoomNaira = round2(
    Math.max(0, dailyLossLimitNaira - todayLossNaira));
  const limitHit = todayLossNaira >= dailyLossLimitNaira;
  const coolOffPrompt = limitHit || losingRun >= 3;
  const suggestedStakeNaira = coolOffPrompt ? 0 : unitNaira;

  const lines = [
    `Bankroll: ${fmt(bankrollNaira)} naira.`,
    `Unit size: ${fmt(unitNaira)} naira `
      + `(${unitAssumed ? 'assumed ' : ''}${unitPct} percent of bankroll). `
      + 'The suggested stake follows the unit.',
    `Daily loss limit: ${fmt(dailyLossLimitNaira)} naira `
      + `(${limitAssumed ? 'assumed ' : ''}${dailyLossLimitPct} percent). `
      + (source === 'ledger'
        ? `Net loss today on your ledger: ${fmt(todayLossNaira)} naira. `
        : `Loss supplied for today: ${fmt(todayLossNaira)} naira. `)
      + `Room left before the limit: ${fmt(remainingLossRoomNaira)} naira.`,
  ];
  if (plannedStakeNaira !== undefined && plannedStakeNaira > unitNaira) {
    lines.push(`Planned stake ${fmt(plannedStakeNaira)} naira is above `
      + `your unit of ${fmt(unitNaira)} naira.`);
  }
  if (limitHit) {
    lines.push('Daily loss limit hit. Stop for today. The limit only '
      + 'works if it stops you before the next stake, not after it.');
  }
  if (losingRun >= 3) {
    lines.push((source === 'ledger'
        ? `Losing run of ${losingRun} on your ledger. Cool off prompt: `
        : `Losing run of ${losingRun} supplied. Cool off prompt: `)
      + 'take a break before the next stake. A run of losses is not '
      + 'a sign the next pick is due.');
  }
  lines.push(coolOffPrompt
    ? 'Suggested stake now: 0 naira. Pause first.'
    : `Suggested stake: ${fmt(suggestedStakeNaira)} naira, one unit.`);

  return { ok: true, bankrollNaira, unitPct, unitAssumed, unitNaira,
    dailyLossLimitPct, limitAssumed, dailyLossLimitNaira,
    todayLossNaira, remainingLossRoomNaira, limitHit, losingRun,
    coolOffPrompt, plannedStakeNaira: plannedStakeNaira ?? null,
    suggestedStakeNaira, lines,
    label: source === 'ledger' ? LEDGER_LABEL : LABEL };
}

// Signed-in BG-01 and BG-06. Inputs come from the own ledger
// entries and saved limits the server passes in. The only caller
// input is the planned next stake, which is a plan, not a fact
// about the past. Thin history refuses with a plain label rather
// than inventing a losing run, and an unset bankroll refuses
// rather than assuming one. Today is the Lagos day. Today loss is
// the net settled loss today, so a win today offsets a loss today.
export const LEDGER_GUARDRAIL_MIN_SETTLED = 3;
const lagosDay = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);

export function ledgerGuardrails({ entries = [], settings = {},
  plannedStakeNaira = undefined, nowMs = Date.now() } = {}) {
  if (plannedStakeNaira !== undefined
      && !num(plannedStakeNaira, 1, 100000000)) {
    return { ok: false, reason: 'planned_stake_invalid', label: LEDGER_LABEL };
  }
  const settled = (Array.isArray(entries) ? entries : [])
    .filter((e) => e && ['won', 'lost', 'void'].includes(e.status)
      && Number.isFinite(Date.parse(e.settledAt || '')))
    .sort((a, b) => Date.parse(a.settledAt) - Date.parse(b.settledAt));
  if (settled.length < LEDGER_GUARDRAIL_MIN_SETTLED) {
    return { ok: false, reason: 'not_enough_history',
      settledCount: settled.length,
      neededSettled: LEDGER_GUARDRAIL_MIN_SETTLED,
      lines: [`Not enough history yet: ${settled.length} settled `
        + `ledger entr${settled.length === 1 ? 'y' : 'ies'}, `
        + `${LEDGER_GUARDRAIL_MIN_SETTLED} needed before this check `
        + 'can judge a losing run. Log and settle your placed codes '
        + 'and the check builds from your own history.'],
      label: 'Not enough history for a ledger guardrail yet. '
        + LEDGER_LABEL };
  }
  const bankrollNaira = settings ? settings.bankrollNaira : null;
  if (!num(bankrollNaira, 1, 1000000000)) {
    return { ok: false, reason: 'bankroll_not_set',
      settledCount: settled.length,
      lines: ['No bankroll saved yet. Save your bankroll and your '
        + 'unit and daily loss percents in dashboard settings, and '
        + 'this check reads them with your ledger. No bankroll is '
        + 'assumed for you.'],
      label: LEDGER_LABEL };
  }
  const today = lagosDay(nowMs);
  const todayProfit = settled
    .filter((e) => lagosDay(Date.parse(e.settledAt)) === today)
    .reduce((sum, e) => sum + (Number(e.profitNaira) || 0), 0);
  const todayLossNaira = round2(Math.max(0, -todayProfit));
  let losingRun = 0;
  for (let i = settled.length - 1; i >= 0 && settled[i].status === 'lost'; i--) {
    losingRun++;
  }
  const guardrail = bankrollGuardrail({
    bankrollNaira,
    ...(num(settings.guardrailUnitPct, 0.1, 10)
      ? { unitPct: settings.guardrailUnitPct } : {}),
    ...(num(settings.guardrailDailyLossLimitPct, 0.1, 100)
      ? { dailyLossLimitPct: settings.guardrailDailyLossLimitPct } : {}),
    todayLossNaira, losingRun, plannedStakeNaira,
  }, { source: 'ledger' });
  if (!guardrail.ok) return { ...guardrail, label: LEDGER_LABEL };
  let tilt = null;
  if (plannedStakeNaira !== undefined) {
    const recent = settled.filter((e) => e.status !== 'void')
      .slice(-50)
      .map((e) => ({ stakeNaira: e.stakeNaira, result: e.status }));
    tilt = tiltCheck({ usualUnitNaira: guardrail.unitNaira,
      plannedStakeNaira, recent }, { source: 'ledger' });
    if (tilt.ok) tilt = { ...tilt, unitSource: 'your saved unit size' };
  }
  const stakePaused = guardrail.coolOffPrompt
    || Boolean(tilt && tilt.pausePrompt);
  return { ok: true, source: 'ledger', selfReported: true,
    settledCount: settled.length, todayLossNaira, losingRun,
    guardrail, tilt, stakePaused,
    suggestedStakeNaira: stakePaused ? 0 : guardrail.suggestedStakeNaira,
    lines: [...guardrail.lines, ...(tilt && tilt.ok ? tilt.lines
      : ['Add a planned stake to run the tilt check against your '
        + 'ledger history.'])],
    label: LEDGER_LABEL };
}
