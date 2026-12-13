// P1-24 Freshness + watchdog.
const SKEW_MS = 5 * 60e3;
export function bundleFreshness(bundle, now = new Date(), maxAgeMs = 6 * 3600e3) {
  if (!bundle?.generatedAt || Number.isNaN(Date.parse(bundle.generatedAt)))
    return { state: 'stale', ageMs: Infinity, userMessage: 'Today\'s analysis is delayed; showing the last verified bundle.' };
  const ageMs = now.getTime() - Date.parse(bundle.generatedAt);
  const fresh = ageMs >= -SKEW_MS && ageMs <= maxAgeMs;
  return { state: fresh ? 'fresh' : 'stale', ageMs,
    userMessage: fresh ? null : 'Today\'s analysis is delayed; showing the last verified bundle.' };
}
export function watchdog(bundle, now, maxAgeMs, alert = () => {}) {
  const f = bundleFreshness(bundle, now, maxAgeMs);
  if (f.state === 'stale') { try { alert({ type: 'stale_bundle', ageMs: f.ageMs }); } catch {} }
  return f;
}
