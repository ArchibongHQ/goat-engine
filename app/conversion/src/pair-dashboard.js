// Pair-summary dashboard surface (CP-38), offline. Turns the pair
// telemetry summary into the view an operator reads: which routes are
// broken, which are wobbling, and the success rate per pair. Pure
// functions over the summary rows, no I/O, no live data. Only
// whitelisted count and flag fields survive, so a user id, booking
// code, leg or secret can never ride into the dashboard. The success
// rate is recomputed from the counts, never trusted from the input.
// Live wiring (an admin route serving this, a live alert sink) is
// still owed; this is the surface, not the proof a route is live.

const HEALTH_ORDER = { broken: 0, degraded: 1, healthy: 2, idle: 3 };
// Below this success rate a route with attempts reads degraded even
// with no current failure streak.
const DEGRADED_RATE = 0.8;
const MAX_TEXT = 120;

function count(value) {
  return Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

function text(value) {
  return typeof value === 'string' && value ? value.slice(0, MAX_TEXT) : null;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function buildPairDashboard(summaryRows, { generatedAt = new Date().toISOString(), alertThreshold = 3 } = {}) {
  if (!Array.isArray(summaryRows)) throw new TypeError('pair summary rows must be an array');
  if (!Number.isInteger(alertThreshold) || alertThreshold < 1) {
    throw new TypeError('alertThreshold must be a positive integer');
  }
  const rows = summaryRows.map((input) => {
    if (!input || typeof input !== 'object' || typeof input.pair !== 'string' || !input.pair) {
      throw new TypeError('each pair summary row needs a pair name');
    }
    const attempts = count(input.attempts);
    const complete = count(input.complete);
    const partial = count(input.partial);
    const successRate = attempts ? (complete + partial) / attempts : null;
    const consecutiveFailures = count(input.consecutiveFailures);
    let health = 'healthy';
    if (attempts === 0) health = 'idle';
    else if (consecutiveFailures >= alertThreshold) health = 'broken';
    else if (consecutiveFailures > 0 || successRate < DEGRADED_RATE) health = 'degraded';
    return {
      pair: input.pair.slice(0, MAX_TEXT),
      health,
      attempts,
      complete,
      partial,
      failed: count(input.failed),
      cachedHits: count(input.cachedHits),
      successRate,
      successRatePct: successRate === null ? 'n/a' : `${(successRate * 100).toFixed(1)}%`,
      avgLatencyMs: Number.isFinite(input.avgLatencyMs) && input.avgLatencyMs >= 0
        ? Math.round(input.avgLatencyMs) : null,
      lastFailureClass: text(input.lastFailureClass),
      consecutiveFailures,
    };
  }).sort((a, b) =>
    HEALTH_ORDER[a.health] - HEALTH_ORDER[b.health]
    || (a.successRate ?? 2) - (b.successRate ?? 2)
    || a.pair.localeCompare(b.pair));

  const totals = {
    pairs: rows.length, attempts: 0, complete: 0, partial: 0, failed: 0,
    cachedHits: 0, successRate: null, broken: 0, degraded: 0, healthy: 0, idle: 0,
  };
  for (const r of rows) {
    totals.attempts += r.attempts;
    totals.complete += r.complete;
    totals.partial += r.partial;
    totals.failed += r.failed;
    totals.cachedHits += r.cachedHits;
    totals[r.health] += 1;
  }
  if (totals.attempts) totals.successRate = (totals.complete + totals.partial) / totals.attempts;
  return { generatedAt: text(generatedAt) ?? new Date().toISOString(), totals, rows };
}

export function pairDashboardFromTelemetry(telemetry, options = {}) {
  if (!telemetry || typeof telemetry.summary !== 'function') {
    throw new TypeError('telemetry with a summary() method is required');
  }
  return buildPairDashboard(telemetry.summary(), options);
}

export function renderPairDashboardHtml(dashboard) {
  if (!dashboard || !Array.isArray(dashboard.rows) || !dashboard.totals) {
    throw new TypeError('a dashboard from buildPairDashboard is required');
  }
  const { totals, rows } = dashboard;
  const head = `<section class="pair-dashboard" aria-label="Conversion pair summary">`
    + `<h2>Conversion pairs</h2>`
    + `<p>${totals.pairs} pairs, ${totals.attempts} attempts, `
    + `${totals.broken} broken, ${totals.degraded} degraded, `
    + `${totals.healthy} healthy, ${totals.idle} idle. `
    + `Generated ${escapeHtml(dashboard.generatedAt ?? '')}.</p>`;
  if (!rows.length) return `${head}<p>No conversion attempts recorded yet.</p></section>`;
  const body = rows.map((r) => '<tr>'
    + `<td>${escapeHtml(r.pair)}</td>`
    + `<td>${r.health}</td>`
    + `<td>${r.successRatePct}</td>`
    + `<td>${r.attempts}</td><td>${r.complete}</td><td>${r.partial}</td><td>${r.failed}</td>`
    + `<td>${r.cachedHits}</td>`
    + `<td>${r.avgLatencyMs === null ? 'n/a' : `${r.avgLatencyMs} ms`}</td>`
    + `<td>${r.consecutiveFailures ? `${r.consecutiveFailures} straight failures` : 'none'}</td>`
    + `<td>${escapeHtml(r.lastFailureClass ?? 'none')}</td>`
    + '</tr>').join('');
  return `${head}<table><thead><tr>`
    + '<th>Pair</th><th>Health</th><th>Success</th><th>Attempts</th>'
    + '<th>Complete</th><th>Partial</th><th>Failed</th><th>Cache hits</th>'
    + '<th>Avg latency</th><th>Failure streak</th><th>Last failure</th>'
    + `</tr></thead><tbody>${body}</tbody></table></section>`;
}
