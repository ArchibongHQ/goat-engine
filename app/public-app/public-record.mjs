// CP-07 and CP-20: public scored record and confidence calibration.
// Reads the same daily-runs scores.json files the website honesty
// feed reads, headline selections only. Misses stay on the page.
// Before 30 scored days the claim is interim and no proven edge is
// claimed. An empty or unreadable record says so, never invents.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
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

export function findRunsDir(env = process.env) {
  if (env.GOAT_RUNS_DIR) return env.GOAT_RUNS_DIR;
  return join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'daily-runs');
}

export function loadPublicRecord({ runsDir = findRunsDir() } = {}) {
  const days = [];
  const bands = new Map();
  let wins = 0, losses = 0, graded = 0, profit = 0, latestDay = null;
  let names = [];
  try { names = readdirSync(runsDir).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort(); }
  catch { names = []; }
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
    const picks = (Array.isArray(doc.picks) ? doc.picks : [])
      .filter((p) => p?.picked === true && p.labelled !== true
        && ['W', 'L', 'P', 'V', 'U'].includes(p.grade))
      .slice(0, 200)
      .map((p) => ({ home: p.home ?? null, away: p.away ?? null,
        market: p.market ?? null, outcome: p.outcome ?? null,
        odds: num(p.odds), result: p.result ?? null, grade: p.grade,
        profitUnits: num(p.profit_units) }));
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
  const claimedN = bandRows.reduce((s, b) => s + b.n, 0);
  return {
    ok: true,
    status: days.length === 0 ? 'empty' : (days.length < TARGET_DAYS ? 'interim' : 'fitted'),
    claim: CLAIM,
    scoredDays: days.length, targetDays: TARGET_DAYS,
    latestScoredDate: days.length ? days[days.length - 1].date : null,
    decisivePicks: decisive, wins, losses, gradedPicks: graded,
    hitRatePct: pct(wins, decisive),
    claimedConfidencePct: claimedN
      ? Math.round(bandRows.reduce((s, b) => s + b.claimedPct * b.n, 0) / claimedN * 10) / 10
      : null,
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
