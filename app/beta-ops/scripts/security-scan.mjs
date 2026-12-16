// CI security scan (Q56 Q71 Q97 Q109): secret patterns across app/ source
// (all source extensions, tests included), DAST prep headers, OpenAPI
// validity, SBOM emit. Exit 1 on any failure. Two exemptions only: the
// fixture allowlist below (files whose job is proving secret detection;
// a real secret in an allowlisted file would be missed, so the list
// stays short and named), and single values that name themselves fake
// inside the value, handled in secretScan so the allowlist need not grow
// for ordinary test fixtures in other slices.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { secretScan, dastHeadersScan, validateOpenApi, buildSbom, policyBoundaryScan } from '../src/ops-security.mjs';
import { securityHeaders } from '../src/security-headers.mjs';

const root = new URL('..', import.meta.url).pathname;
const appRoot = new URL('../..', import.meta.url).pathname;
const FIXTURE_ALLOWLIST = new Set([
  'liveproof-publicapp/fake-vendors.mjs',
  'liveproof-publicapp/test/liveproof.test.mjs',
  'liveproof-q45plus/test/liveproof.test.mjs',
  'liveproof-q45plus/test/review.test.mjs',
  'qqueue/money-data/test/money-data.test.mjs',
  'liveproof-userdash/test/review.test.mjs',
  'qqueue/infra-obs/test/observability.test.mjs',
]);
const SOURCE = /\.(mjs|js|ts|tsx|jsx|json|md|yml|yaml|html|sql|sh|env|example)$/;
let fail = 0; let scanned = 0;
const walk = (d) => {
  for (const e of readdirSync(d)) {
    if (e === 'node_modules' || e === '.git') continue;
    const p = join(d, e);
    if (statSync(p).isDirectory()) walk(p);
    else if (SOURCE.test(e) || e.startsWith('.env')) {
      const rel = relative(appRoot, p);
      if (FIXTURE_ALLOWLIST.has(rel)) continue;
      scanned += 1;
      const text = readFileSync(p, 'utf8');
      const scan = secretScan(text);
      if (!scan.ok) { console.error(`secret-scan: ${rel} ${scan.hits.join(',')}`); fail = 1; }
      if (rel.startsWith('beta-ops/src/')) {
        const boundary = policyBoundaryScan(text, { layer: 'web' });
        if (!boundary.ok) { console.error(`policy-boundary: ${rel} ${boundary.problems.join(',')}`); fail = 1; }
      }
    }
  }
};
walk(appRoot);
const headers = dastHeadersScan(securityHeaders({ nonce: 'ci' }));
if (!headers.ok) { console.error(`headers: ${headers.problems.join(',')}`); fail = 1; }
const openapi = validateOpenApi(JSON.parse(readFileSync(join(root, 'openapi.json'), 'utf8')));
if (!openapi.ok) { console.error(`openapi: ${openapi.problems.join(',')}`); fail = 1; }
const sbom = buildSbom([JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))]);
console.log(`security-scan: files=${scanned} allowlisted=${FIXTURE_ALLOWLIST.size} headers ok=${headers.ok} openapi paths=${openapi.pathCount} sbom components=${sbom.components.length}`);
process.exit(fail);
