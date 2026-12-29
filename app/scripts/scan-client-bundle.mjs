// Q56 CI gate: secret scan over the client bundle the public app
// actually serves (page, script, style, service worker, manifest,
// icon), not only
// source files. Anything in these bytes is public by definition, so
// provider key shapes and the local placeholder secrets are banned
// outright, with no fixture allowlist: a client bundle has no
// legitimate reason to carry either.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { secretScan } from '../beta-ops/src/ops-security.mjs';
import { MANIFEST, ICON_SVG, SERVICE_WORKER } from '../public-app/refill2.mjs';

const PLACEHOLDER_SECRETS = [
  'local-placeholder-webhook-secret',
  'local-placeholder-parity-secret',
  'GOAT_VAPID_PRIVATE_KEY',
  'PAYSTACK_SECRET_KEY',
  'BACHS_WEBHOOK_SECRET',
];

// The exact served set. A scan of fewer bytes than the app serves
// proves nothing, so a missing, blank, non-text or unknown asset
// refuses instead of passing clean on a partial bundle (D16).
export const EXPECTED_ASSETS = [
  'index.html', 'app.js', 'app.css',
  'service-worker.js', 'manifest.webmanifest', 'icon.svg',
];

export function scanBundle(assets) {
  const problems = [];
  if (!assets || typeof assets !== 'object') {
    return { ok: false, problems: ['bundle is not an asset map'], assets: 0 };
  }
  for (const name of EXPECTED_ASSETS) {
    if (!(name in assets)) problems.push(`missing asset: ${name}`);
  }
  for (const [name, text] of Object.entries(assets)) {
    if (!EXPECTED_ASSETS.includes(name)) {
      problems.push(`unknown asset: ${name}`);
      continue;
    }
    if (typeof text !== 'string') {
      problems.push(`${name}: not text`);
      continue;
    }
    if (!text.trim()) {
      problems.push(`${name}: empty`);
      continue;
    }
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
    'app.js': readFileSync(new URL('../public-app/app.js', import.meta.url), 'utf8'),
    'app.css': readFileSync(new URL('../public-app/app.css', import.meta.url), 'utf8'),
    'service-worker.js': SERVICE_WORKER,
    'manifest.webmanifest': JSON.stringify(MANIFEST),
    'icon.svg': ICON_SVG,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length > 2) {
    console.error('usage: node scripts/scan-client-bundle.mjs');
    process.exit(2);
  }
  const r = scanBundle(servedBundle());
  if (!r.ok) {
    for (const p of r.problems) console.error(`bundle-scan: ${p}`);
    process.exit(1);
  }
  console.log(`bundle-scan: ok assets=${r.assets} secrets=0 placeholders=0`);
}
