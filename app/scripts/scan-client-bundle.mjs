// Q56 CI gate: secret scan over the client bundle the public app
// actually serves (page, service worker, manifest, icon), not only
// source files. Anything in these bytes is public by definition, so
// provider key shapes and the local placeholder secrets are banned
// outright, with no fixture allowlist: a client bundle has no
// legitimate reason to carry either.
import { readFileSync } from 'node:fs';
import { secretScan } from '../beta-ops/src/ops-security.mjs';
import { PWA_MANIFEST, PWA_ICON_SVG, SERVICE_WORKER_JS } from '../public-app/first-run.mjs';

const PLACEHOLDER_SECRETS = [
  'local-placeholder-webhook-secret',
  'local-placeholder-parity-secret',
  'GOAT_VAPID_PRIVATE_KEY',
  'PAYSTACK_SECRET_KEY',
  'BACHS_WEBHOOK_SECRET',
];

export function scanBundle(assets) {
  const problems = [];
  for (const [name, text] of Object.entries(assets)) {
    const scan = secretScan(text);
    if (!scan.ok) problems.push(`${name}: secret pattern ${scan.hits.join(',')}`);
    for (const banned of PLACEHOLDER_SECRETS) {
      if (text.includes(banned)) problems.push(`${name}: carries ${banned}`);
    }
  }
  return { ok: problems.length === 0, problems, assets: Object.keys(assets).length };
}

export function servedBundle() {
  return {
    'index.html': readFileSync(new URL('../public-app/index.html', import.meta.url), 'utf8'),
    'service-worker.js': SERVICE_WORKER_JS,
    'manifest.webmanifest': JSON.stringify(PWA_MANIFEST),
    'icon.svg': PWA_ICON_SVG,
  };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const r = scanBundle(servedBundle());
  if (!r.ok) {
    for (const p of r.problems) console.error(`bundle-scan: ${p}`);
    process.exit(1);
  }
  console.log(`bundle-scan: ok assets=${r.assets} secrets=0 placeholders=0`);
}
