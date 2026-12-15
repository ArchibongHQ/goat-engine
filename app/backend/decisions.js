// Owner decisions, 15 Dec 2026. Recorded here so localhost code, docs and
// later deployment read one source. Nothing here buys, hosts or deploys.
export const DECISIONS_2026_12_15 = Object.freeze({
  challenge: Object.freeze({
    maxPerDay: 5, onePerCategory: true, prizeDoubling: 'literal',
  }),
  promotion: Object.freeze({
    minScoredDays: 7, minPairedPicks: 3000,
    note: '7 days, not 28 or 30; other bars unchanged',
  }),
  deploy: Object.freeze({
    host: 'hetzner-frankfurt', deployer: 'coolify-or-dokploy',
    analytics: 'umami', sessionReplay: 'microsoft-clarity',
    dashboards: 'metabase', timing: 'when-ready-to-deploy',
  }),
  vendors: Object.freeze({
    database: 'neon', auth: 'clerk', email: 'resend',
    cache: 'upstash', errors: 'sentry',
    productAnalytics: 'umami-clarity-metabase',
  }),
});
