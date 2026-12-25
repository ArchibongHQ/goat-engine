// Aggregated, permission-filtered home record for the God Mode home view.
// One record feeds every home panel, whichever presentation route wins:
// the adapted Lamplight React island or the clean room rebuild. Every
// panel names its source and freshness. Missing joins read unknown,
// never green. Slip codes, picks, odds per leg and subscriber identity
// never leave this module. The money panel joins only for a role with
// payments permission, or the Owner.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { isOwner } from './god-mode.mjs';
import { calendarDate } from './run-date.mjs';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const text = (v, limit = 160) => (typeof v === 'string' && v.trim()
  ? v.trim().slice(0, limit) : null);

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
}
function freshness(path, now) {
  try {
    const ageMs = now - statSync(path).mtimeMs;
    return { state: ageMs > 26 * 3600000 ? 'stale' : 'fresh',
      ageMinutes: Math.round(ageMs / 60000) };
  } catch { return { state: 'missing', ageMinutes: null }; }
}
function record(runDir, names, now) {
  for (const name of names) {
    const path = join(runDir || '', name);
    const value = readJson(path);
    if (value !== null) return { value, source: name, freshness: freshness(path, now) };
  }
  return { value: null, source: names[0],
    freshness: freshness(join(runDir || '', names[0]), now) };
}
function discoverRuns(dailyRunsDir) {
  try {
    return readdirSync(dailyRunsDir, { withFileTypes: true })
      .filter((e) => e.isDirectory() && calendarDate(e.name)
        && /^\d{4}-\d{2}-\d{2}(?:-[a-z0-9-]+)?$/i.test(e.name))
      .map((e) => {
        let mtimeMs = 0;
        try { mtimeMs = statSync(join(dailyRunsDir, e.name)).mtimeMs; } catch {}
        return { runId: e.name, date: e.name.slice(0, 10), mtimeMs };
      })
      .sort((a, b) => b.date.localeCompare(a.date) || b.mtimeMs - a.mtimeMs);
  } catch { return []; }
}
const panelFreshness = (rec) => rec.value === null
  ? { state: 'missing', ageMinutes: rec.freshness.ageMinutes }
  : rec.freshness;

function kickoffHour(value) {
  const match = String(value || '').match(/[ T](\d{2}):\d{2}/);
  return match ? Number(match[1]) : null;
}
function targetOdds(name) {
  const match = String(name || '').match(/(?:bold|long|steady)\s+(\d+(?:\.\d+)?)/i)
    || String(name || '').match(/^(\d+(?:\.\d+)?)\s*odds/i);
  return match ? Number(match[1]) : null;
}

export function buildHomeRecord({ dailyRunsDir, operations = null,
  now = Date.now(), role = null, permissions = [] } = {}) {
  const runs = discoverRuns(dailyRunsDir);
  const latest = runs[0] || null;
  const runDir = latest ? join(dailyRunsDir, latest.runId) : null;
  const date = latest?.date || null;
  const verdictsRec = record(runDir, ['verdicts.json'], now);
  const slipsRec = record(runDir, ['slips.json', 'slips_arbiter.json'], now);
  const codesRec = record(runDir, ['codes.json'], now);
  const arbiterRec = record(runDir, ['arbiter_record.json'], now);
  const withheldRec = record(runDir,
    date ? [`withheld_${date}.json`] : ['withheld.json'], now);

  const verdicts = arr(verdictsRec.value?.verdicts);
  const selections = verdicts.filter((v) => v?.verdict === 'SELECTION');
  const drops = arr(codesRec.value?.drops);
  const droppedIds = new Set(drops.map((d) => d?.eventId).filter(Boolean));
  const withheld = withheldRec.value;
  const withheldOpen = Boolean(withheld && withheld.fixed !== true
    && String(withheld.status || '').toLowerCase() !== 'fixed');
  const opsRun = arr(operations?.runs)[0] || null;
  const stages = arr(opsRun?.stages);
  const failedStages = stages.filter((s) => s.state === 'failed');
  const deliveryStage = stages.find((s) => s.name === 'delivery') || null;

  const windows = verdicts.map((v, index) => {
    const id = text(v?.eventId || v?.fixture_id, 80) || `fixture-${index + 1}`;
    const isSelection = v?.verdict === 'SELECTION';
    const state = droppedIds.has(id) ? 'warning' : isSelection ? 'lit' : 'dim';
    return {
      id,
      label: [text(v?.home, 60), text(v?.away, 60)].filter(Boolean).join(' v ')
        || 'Fixture name not recorded',
      league: text(v?.league, 80),
      kickoffWAT: text(v?.kickoff_wat || v?.kickoff, 40),
      hour: kickoffHour(v?.kickoff_wat || v?.kickoff),
      state,
      reason: state === 'warning'
        ? text(drops.find((d) => d?.eventId === id)?.reason, 80) || 'dropped at booking'
        : state === 'dim'
          ? text(v?.no_bet_reason || v?.reason_code || v?.watchlist_reason, 160)
            || 'No bet. Reason not recorded.'
          : null,
    };
  });
  const bookedIds = new Set();
  for (const slip of arr(slipsRec.value?.slips)) {
    for (const leg of arr(slip?.legs)) {
      if (leg?.eventId) bookedIds.add(leg.eventId);
    }
  }
  const arbiterSummary = obj(arbiterRec.value?.summary);
  const fixtureRing = {
    state: !verdicts.length ? 'unknown'
      : verdictsRec.freshness.state === 'stale' ? 'stale' : 'joined',
    source: verdictsRec.source, freshness: panelFreshness(verdictsRec),
    centre: {
      analysed: verdicts.length || null,
      selections: verdicts.length ? selections.length : null,
      noBets: verdicts.length ? verdicts.length - selections.length : null,
      dropped: drops.length,
      coverageWords: verdicts.length
        ? `${selections.length} selections from ${verdicts.length} fixtures analysed`
        : 'Fixture coverage unknown. No verdicts record is joined.',
    },
    windows,
    tabs: {
      arbiterFinal: arbiterRec.value
        ? { state: 'joined', chosen: num(arbiterSummary.chosen),
          source: arbiterRec.source }
        : { state: 'unknown', chosen: null, source: arbiterRec.source,
          note: 'No Arbiter record joined. Final state is not claimed.' },
      goat: { state: verdicts.length ? 'joined' : 'unknown',
        selections: verdicts.length ? selections.length : null,
        source: verdictsRec.source },
      oracle: arbiterRec.value
        ? { state: 'joined', chosen: num(arbiterSummary.chosen_oracle),
          source: arbiterRec.source }
        : { state: 'unknown', chosen: null, source: arbiterRec.source },
      booked: codesRec.value
        ? { state: 'joined', uniqueFixtures: bookedIds.size || null,
          source: codesRec.source,
          note: 'Booked fixture count only. Codes and picks stay off the home view.' }
        : { state: 'unknown', uniqueFixtures: null, source: codesRec.source },
    },
  };

  const hours = new Map();
  for (const window of windows) {
    if (window.hour === null) continue;
    const row = hours.get(window.hour)
      || { hour: window.hour, fixtures: 0, selections: 0, noBets: 0, warnings: 0 };
    row.fixtures += 1;
    if (window.state === 'lit') row.selections += 1;
    if (window.state === 'dim') row.noBets += 1;
    if (window.state === 'warning') row.warnings += 1;
    hours.set(window.hour, row);
  }
  const kickoffHours = [...hours.values()].sort((a, b) => a.hour - b.hour);

  const codedByName = new Map(arr(codesRec.value?.slips).map((s) => [
    s?.name || s?.category || s?.display_name, s]));
  const dropSlips = new Set(drops.map((d) => d?.slip).filter(Boolean));
  const categories = arr(slipsRec.value?.slips).map((s) => {
    const name = text(s?.name || s?.category || s?.display_name, 80) || 'unnamed';
    const legs = Array.isArray(s?.legs) ? s.legs.length : num(s?.legs);
    const coded = codedByName.get(name);
    const achieved = num(coded?.achieved_odds ?? s?.achieved_odds ?? s?.combined_odds);
    const target = targetOdds(name);
    const belowHalf = Boolean(coded?.code && target && achieved !== null
      && achieved < target / 2);
    const state = !legs ? 'dim'
      : belowHalf || dropSlips.has(name) ? 'warning' : 'lit';
    return { name, category: text(s?.category, 60), legs,
      booked: Boolean(coded?.code || s?.code), achievedOdds: achieved,
      targetOdds: target, state,
      reason: state === 'dim'
        ? text(s?.empty_reason, 200) || 'Empty. Reason not recorded.'
        : belowHalf
          ? `Booked at ${achieved} odds, below half the named ${target} odds target.`
          : dropSlips.has(name) ? 'Lost legs at booking. See the drop record.'
            : legs !== null && legs > 0 && legs < 3 ? 'Thin slip, shipped short.' : null };
  });
  const slipGrid = {
    state: !categories.length ? 'unknown'
      : slipsRec.freshness.state === 'stale' ? 'stale' : 'joined',
    source: slipsRec.source, freshness: panelFreshness(slipsRec),
    categories,
    counts: { total: categories.length || null,
      lit: categories.filter((c) => c.state === 'lit').length,
      dim: categories.filter((c) => c.state === 'dim').length,
      warning: categories.filter((c) => c.state === 'warning').length },
    note: 'Category health only. Codes and picks stay off the home view by default.',
  };

  const familyCounts = {};
  for (const v of selections) {
    const family = text(v?.family || v?.market_family, 60);
    if (family) familyCounts[family] = (familyCounts[family] || 0) + 1;
  }
  const originShares = arbiterRec.value ? {
    state: 'joined', source: arbiterRec.source,
    freshness: panelFreshness(arbiterRec),
    chosenGoat: num(arbiterSummary.chosen_goat),
    chosenOracle: num(arbiterSummary.chosen_oracle),
    disagreements: num(arbiterSummary.disagreements),
    sampleSize: num(arbiterSummary.chosen)
      ?? arr(arbiterRec.value?.final_picks).length ?? null,
    marketFamilies: familyCounts,
    note: 'Shares carry their sample size. Small samples are not proof.',
  } : {
    state: 'unknown', source: arbiterRec.source,
    freshness: panelFreshness(arbiterRec),
    chosenGoat: null, chosenOracle: null, disagreements: null,
    sampleSize: null, marketFamilies: familyCounts,
    note: 'No Arbiter record joined. Selection origin is unknown, not guessed.',
  };

  const byDate = new Map();
  for (const run of runs) {
    if (byDate.has(run.date)) continue;
    const dir = join(dailyRunsDir, run.runId);
    const withheldDay = readJson(join(dir, `withheld_${run.date}.json`));
    const codes = readJson(join(dir, 'codes.json'));
    const hasCode = codes && Object.values(obj(codes.codes)).some(Boolean);
    const hasVerdicts = Boolean(readJson(join(dir, 'verdicts.json')));
    byDate.set(run.date, {
      date: run.date, runId: run.runId,
      state: withheldDay && withheldDay.fixed !== true ? 'withheld'
        : hasCode ? 'booked' : hasVerdicts ? 'analysed' : 'unknown',
      source: withheldDay ? `withheld_${run.date}.json`
        : hasCode ? 'codes.json' : hasVerdicts ? 'verdicts.json' : 'no record joined',
    });
  }
  const days = [];
  const today = new Date(now);
  for (let offset = 29; offset >= 0; offset -= 1) {
    const day = new Date(today.getTime() - offset * 86400000);
    const key = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Lagos',
      year: 'numeric', month: '2-digit', day: '2-digit' }).format(day);
    days.push(byDate.get(key)
      || { date: key, runId: null, state: 'unknown', source: 'no record joined' });
  }
  const calendar = { state: byDate.size ? 'joined' : 'unknown',
    source: 'daily run folders', freshness: { state: byDate.size ? 'fresh' : 'missing',
      ageMinutes: null }, days,
    note: 'Booked means codes were minted. Delivery proof sits in the delivery stage, not here.' };

  const events = [];
  if (withheldOpen) {
    events.push({ kind: 'withheld', state: 'failed', atWAT: null,
      title: `Board withheld for ${date}`,
      detail: arr(withheld?.failing_checks)
        .map((c) => text(c?.id || c?.title || c, 100)).filter(Boolean).join(', ')
        || 'Failing checks not recorded.',
      source: withheldRec.source });
  }
  for (const stage of failedStages) {
    events.push({ kind: 'stage_failed', state: 'failed',
      atWAT: stage.lastSuccessAtWAT || null,
      title: `${stage.name} stage failed`, detail: stage.nextAction,
      source: stage.source });
  }
  if (deliveryStage?.state === 'passed') {
    events.push({ kind: 'delivery', state: 'passed',
      atWAT: deliveryStage.lastSuccessAtWAT || null,
      title: 'Delivery receipts joined',
      detail: `${deliveryStage.detail?.receipts ?? 'Unknown count'} receipts. Codes and chat identifiers are stripped.`,
      source: deliveryStage.source });
  }
  const eventFeed = { state: events.length ? 'joined' : 'unknown',
    source: 'withheld record, stage records and delivery ledger',
    freshness: panelFreshness(withheldRec), events,
    note: events.length ? 'Real recorded events only. Nothing here is simulated.'
      : 'No event record joined. The feed reads unknown, never invented.' };

  const deadlines = windows
    .filter((w) => w.kickoffWAT && Date.parse(w.kickoffWAT.replace(' ', 'T')) > now)
    .sort((a, b) => String(a.kickoffWAT).localeCompare(String(b.kickoffWAT)))
    .slice(0, 5)
    .map((w) => ({ kind: 'kickoff', label: w.label, atWAT: w.kickoffWAT,
      state: w.state, source: verdictsRec.source }));

  const canSeeMoney = isOwner(role) || permissions.includes('payments:view');
  const money = canSeeMoney ? {
    state: operations?.internal?.paymentsOps?.state || 'unknown',
    source: 'operations payments record',
    freshness: { state: operations ? 'fresh' : 'missing', ageMinutes: null },
    payments: operations?.internal?.paymentsOps || null,
    tokenPass: operations?.internal?.tokenPass
      || { state: 'not_purchased', remaining: null, burnRatePerHour: null },
    note: 'Aggregate money only. Token Pass reads not purchased or unknown until bought and wired.',
  } : {
    state: 'not_permitted', source: 'permission catalogue',
    freshness: { state: 'fresh', ageMinutes: 0 },
    payments: null, tokenPass: null,
    note: 'Money panel needs payments permission. Nothing is shown without it.',
  };

  const headline = withheldOpen ? {
    state: 'failed',
    sentence: `Today's board is withheld. ${arr(withheld?.failing_checks).length || 'Named'} gate check failed and ${verdicts.length || 'an unknown number of'} fixtures are affected. No fallback board was delivered.`,
    source: withheldRec.source, freshness: panelFreshness(withheldRec),
  } : failedStages.length ? {
    state: 'failed',
    sentence: `The ${failedStages[0].name} stage failed. ${failedStages[0].nextAction}`,
    source: failedStages[0].source,
    freshness: failedStages[0].freshness || { state: 'missing', ageMinutes: null },
  } : verdicts.length ? {
    state: deliveryStage?.state === 'passed' ? 'passed' : 'unknown',
    sentence: deliveryStage?.state === 'passed'
      ? `Board delivered with ${slipGrid.counts.lit + slipGrid.counts.warning} coded slip categories from ${verdicts.length} fixtures analysed.`
      : `${selections.length} selections from ${verdicts.length} fixtures analysed. Delivery proof is ${deliveryStage?.state || 'unknown'}, so delivery is not claimed.`,
    source: verdictsRec.source, freshness: panelFreshness(verdictsRec),
  } : {
    state: 'unknown',
    sentence: 'Board state is unknown. No verdicts record is joined, so nothing here reads green.',
    source: verdictsRec.source, freshness: panelFreshness(verdictsRec),
  };

  return {
    ok: true, date, runId: latest?.runId || null,
    generatedAtWAT: new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit',
      minute: '2-digit', hour12: false }).format(new Date(now)) + ' WAT',
    headline,
    stageStrip: stages.map((s) => ({ name: s.name, state: s.state,
      lastSuccessAtWAT: s.lastSuccessAtWAT, durationMs: s.durationMs,
      source: s.source, freshness: s.freshness, nextAction: s.nextAction })),
    fixtureRing, kickoffHours, slipGrid, originShares, calendar,
    eventFeed, deadlines, money,
    quickActions: {
      openIncidents: operations?.wall?.openIncidents ?? (withheldOpen ? 1 : 0),
      deliveryFailures: deliveryStage?.detail?.failures ?? null,
      emptyCategories: slipGrid.counts.dim,
      warningCategories: slipGrid.counts.warning,
      source: 'operations wall and slip grid',
    },
    privacy: { identityHiddenByDefault: true, codesOnHome: false,
      picksOnHome: false, simulatedEvents: false },
  };
}
