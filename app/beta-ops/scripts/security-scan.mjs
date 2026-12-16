// CI security scan (Q56 Q71 Q97 Q109): secret patterns in this package,
// DAST prep headers, OpenAPI validity, SBOM emit. Exit 1 on any failure.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { secretScan, dastHeadersScan, validateOpenApi, buildSbom, policyBoundaryScan } from '../src/ops-security.mjs';
import { securityHeaders } from '../src/security-headers.mjs';

const root = new URL('..', import.meta.url).pathname;
let fail = 0;
const walk = (d) => {
  for (const e of readdirSync(d)) {
    const p = join(d, e);
    if (statSync(p).isDirectory()) walk(p);
    else if (/\.(mjs|json|md|yml|html)$/.test(e) && !p.includes('/test/')) {
      const text = readFileSync(p, 'utf8');
      const scan = secretScan(text);
      if (!scan.ok) { console.error(`secret-scan: ${p} ${scan.hits.join(',')}`); fail = 1; }
      const boundary = policyBoundaryScan(text, { layer: 'web' });
      if (p.includes('/src/') && !boundary.ok) { console.error(`policy-boundary: ${p} ${boundary.problems.join(',')}`); fail = 1; }
    }
  }
};
walk(root);
const headers = dastHeadersScan(securityHeaders({ nonce: 'ci' }));
if (!headers.ok) { console.error(`headers: ${headers.problems.join(',')}`); fail = 1; }
const openapi = validateOpenApi(JSON.parse(readFileSync(join(root, 'openapi.json'), 'utf8')));
if (!openapi.ok) { console.error(`openapi: ${openapi.problems.join(',')}`); fail = 1; }
const sbom = buildSbom([JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))]);
console.log(`security-scan: headers ok=${headers.ok} openapi paths=${openapi.pathCount} sbom components=${sbom.components.length}`);
process.exit(fail);
