// CP-07 and CP-20: public scored record and confidence calibration.
// Reads the same daily-runs scores.json files the website honesty
// feed reads, headline selections only. Misses stay on the page.
// Before 30 scored days the claim is interim and no proven edge is
// claimed. An empty or unreadable record says so, never invents.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

export const TARGET_DAYS = 30;
const CLAIM = 'No proven edge yet. Confidence is interim judgement, '
  + 'checked against results daily. Fitted calibration after about '
  + '30 scored days.';
const esc = (v) => String(v ?? '').replace(/[&<>"]/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const int = (v) => (Number.isInteger(v) && v >= 0 ? v : 0);
const pct = (a, b) => (b > 0 ? Math.round((1000 * a) / b) / 10 : null);
// Same headline denominator as files/calibration_website_feed.py:
// in_slip legs on a stamped day, unlabelled rows on a legacy day.
const gradeOf = (p) => (typeof p?.grade === 'string' ? p.grade : p?.grade?.outcome);
const isLabelled = (p) => p?.labelled === true || p?.slip_eligible === false
  || (Array.isArray(p?.gate_labels) && p.gate_labels.length > 0);
const headlinePicks = (picks) => {
  const rows = (Array.isArray(picks) ? picks : []).filter((p) => p && typeof p === 'object');
  return rows.some((p) => p.in_slip !== null && p.in_slip !== undefined)
    ? rows.filter((p) => p.in_slip)
    : rows.filter((p) => !isLabelled(p));
};

// Lane800: a directory name with date shape is not a calendar
// day. Shape-only loading counted 2026-02-30 as a scored day and
// latest date. Round-trip every name: the parsed instant
// formatted back must equal the name exactly. Impossible names
// are excluded and counted, never scored or latest.
export function isCalendarDay(name) {
  if (typeof name !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(name)) {
    return false;
  }
  const ms = Date.parse(`${name}T00:00:00Z`);
  return Number.isFinite(ms)
    && new Date(ms).toISOString().slice(0, 10) === name;
}

export function runDateNames(runsDir) {
  let shaped = [];
  try {
    // Lane807 review: only directories count. A plain file with
    // a date name is not a run day and must not hide the board.
    shaped = readdirSync(runsDir)
      .filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d))
      .filter((d) => {
        try { return statSync(join(runsDir, d)).isDirectory(); }
        catch { return false; }
      }).sort();
  } catch { shaped = []; }
  const names = shaped.filter(isCalendarDay);
  return { names, invalidDateDirectories: shaped.length - names.length };
}

export function findRunsDir(env = process.env) {
  if (env.GOAT_RUNS_DIR) return env.GOAT_RUNS_DIR;
  return join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'daily-runs');
}

export function loadPublicRecord({ runsDir = findRunsDir() } = {}) {
  const days = [];
  const bands = new Map();
  let wins = 0, losses = 0, graded = 0, profit = 0, latestDay = null;
  let confSum = 0, confN = 0;
  const { names, invalidDateDirectories } = runDateNames(runsDir);
  for (const date of names) {
    let doc;
    try { doc = JSON.parse(readFileSync(join(runsDir, date, 'scores.json'), 'utf8')); }
    catch { continue; }
    const o = doc?.summary?.overall || {};
    if (!int(o.n_graded)) continue;
    const w = int(o.n_win), l = int(o.n_loss);
    wins += w; losses += l; graded += int(o.n_graded);
    profit += num(o.profit_units) ?? 0;
    days.push({ date, graded: int(o.n_graded), wins: w, losses: l,
      pushes: int(o.n_push), hitRatePct: pct(w, w + l),
      profitUnits: num(o.profit_units) });
    for (const b of (Array.isArray(doc.by_confidence_band) ? doc.by_confidence_band : [])) {
      if (typeof b?.band !== 'string' || num(b.claimed) === null) continue;
      const row = bands.get(b.band) || { band: b.band, claimed: b.claimed, wins: 0, losses: 0 };
      row.wins += int(b.n_win); row.losses += int(b.n_loss);
      bands.set(b.band, row);
    }
    const headline = headlinePicks(doc.picks);
    for (const pick of headline) {
      if (!['W', 'L'].includes(gradeOf(pick))) continue;
      const conf = num(pick.confidence);
      if (conf === null || conf < 0 || conf > 100) continue;
      confSum += conf; confN += 1;
    }
    const picks = headline
      .filter((p) => ['W', 'L', 'P', 'V', 'U'].includes(gradeOf(p)))
      .slice(0, 200)
      .map((p) => ({ home: p.home ?? null, away: p.away ?? null,
        market: p.market ?? null, outcome: p.outcome ?? null,
        odds: num(p.odds), result: p.result ?? null, grade: gradeOf(p),
        profitUnits: num(p.profit_units ?? p.grade?.profit_units) }));
    latestDay = { date, picks };
  }
  const decisive = wins + losses;
  const bandRows = [...bands.values()]
    .map((b) => { const n = b.wins + b.losses; const hit = pct(b.wins, n);
      const claimedPct = Math.round(b.claimed * 1000) / 10;
      return { band: b.band, n, wins: b.wins, losses: b.losses, claimedPct,
        hitRatePct: hit, gapPct: hit === null ? null : Math.round((hit - claimedPct) * 10) / 10 }; })
    .filter((b) => b.n > 0)
    .sort((a, b) => a.band.localeCompare(b.band));
  const bandN = bandRows.reduce((s, b) => s + b.n, 0);
  // Per-pick mean, never the band midpoint, so this surface agrees
  // with calibration.json. Band fallback only when no pick row
  // carries a recorded confidence.
  const claimedN = confN || bandN;
  return {
    ok: true,
    status: days.length === 0 ? 'empty' : (days.length < TARGET_DAYS ? 'interim' : 'fitted'),
    claim: CLAIM,
    scoredDays: days.length, targetDays: TARGET_DAYS,
    invalidDateDirectories,
    latestScoredDate: days.length ? days[days.length - 1].date : null,
    decisivePicks: decisive, wins, losses, gradedPicks: graded,
    hitRatePct: pct(wins, decisive),
    claimedConfidencePct: confN
      ? Math.round((confSum / confN) * 10) / 10
      : (bandN
        ? Math.round(bandRows.reduce((s, b) => s + b.claimedPct * b.n, 0) / bandN * 10) / 10
        : null),
    claimedConfidenceN: claimedN,
    claimedConfidenceDenominator: 'decisive headline picks with a '
      + 'recorded confidence (mean of per-pick confidence, not band '
      + 'midpoints)',
    profitUnits: days.length ? Math.round(profit * 100) / 100 : null,
    roiPct: graded ? Math.round((profit / graded) * 1000) / 10 : null,
    stakeNote: 'Flat 1 unit per pick, singles equivalent. The '
      + 'accumulator payout is not claimed here.',
    bands: bandRows,
    days: days.slice(-60).reverse(),
    latestDay,
    source: 'daily-runs scores.json, headline selections only',
    emptyNote: days.length ? null
      : 'No scored day is published yet. The record starts with the '
        + 'first settled board and nothing is backfilled.',
  };
}

export function recordPage(record) {
  const head = '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width,initial-scale=1">'
    + '<link rel="icon" href="/icon.svg" type="image/svg+xml">'
    + '<title>Public scored record</title></head><body><main>';
  const foot = '<p><a href="/trust">Trust pages</a> · <a href="/">Home</a></p>'
    + '<p>18+ only. Analysis only, no profit promise. Past results '
    + 'do not guarantee future results.</p></main></body></html>';
  if (!record.scoredDays) {
    return head + '<h1>Public scored record</h1><p>' + esc(record.claim)
      + '</p><p>' + esc(record.emptyNote) + '</p>' + foot;
  }
  const bandRows = record.bands.map((b) => '<tr><td>' + esc(b.band)
    + '</td><td>' + b.n + '</td><td>' + b.claimedPct + '%</td><td>'
    + b.hitRatePct + '%</td><td>' + b.gapPct + ' points</td></tr>').join('');
  const dayRows = record.days.map((d) => '<tr><td>' + esc(d.date)
    + '</td><td>' + d.wins + ' won, ' + d.losses + ' lost</td><td>'
    + (d.hitRatePct === null ? 'not available' : d.hitRatePct + '%')
    + '</td></tr>').join('');
  const pickRows = (record.latestDay?.picks || []).map((p) => '<li>'
    + esc(p.home) + ' v ' + esc(p.away) + ', ' + esc(p.market) + ' '
    + esc(p.outcome) + ' at ' + esc(p.odds ?? 'odds not recorded')
    + ', result ' + esc(p.result ?? 'not recorded') + ', grade '
    + esc(p.grade) + '</li>').join('');
  return head + '<h1>Public scored record</h1>'
    + '<p>' + esc(record.claim) + '</p>'
    + '<p>' + record.scoredDays + ' scored days of ' + record.targetDays
    + ' needed for fitted calibration. Latest scored day '
    + esc(record.latestScoredDate) + '. ' + record.wins + ' won and '
    + record.losses + ' lost from ' + record.decisivePicks
    + ' decisive picks, hit rate ' + record.hitRatePct
    + '% against claimed confidence ' + record.claimedConfidencePct + '%.</p>'
    + '<p>Flat stake result: ' + record.profitUnits + ' units, ROI '
    + record.roiPct + '%. ' + esc(record.stakeNote) + '</p>'
    + '<h2>Confidence calibration by band</h2><table><thead><tr>'
    + '<th>Band</th><th>Picks</th><th>Claimed</th><th>Hit rate</th>'
    + '<th>Gap</th></tr></thead><tbody>' + bandRows + '</tbody></table>'
    + '<h2>Scored days, misses included</h2><table><tbody>' + dayRows
    + '</tbody></table>'
    + '<h2>Latest scored day picks</h2><ul>' + pickRows + '</ul>'
    + '<p>Source: ' + esc(record.source) + '.</p>' + foot;
}
