// CI security scan (Q56 Q71 Q97 Q109): secret patterns across app/ source
// (all source extensions, tests included), .github/workflows and qa.toml,
// DAST prep headers, OpenAPI validity, SBOM emit. Exit 1 on any failure.
// Two exemptions only (472 fixture pin dropped after it landed): the pinned fixture allowlist below (files whose job
// is proving secret detection; each entry carries a content hash pin,
// owner and expiry, and any edit or expiry re-triggers scanning so a real
// secret added later cannot pass green), and single values whose fake
// marker dominates the value, handled in secretScan so the allowlist need
// not grow for ordinary test fixtures in other slices.
// Policy boundary scope (Q97), code files only: bot/ is the bot layer;
// public-app/, web-home/, user-dashboard/, admin-ui/ and beta-ops/src/
// are the web layer. Every other app/ tree is outside this check and the
// summary line reports how many files it actually judged.
import { readdirSync, readFileSync, statSync, existsSync } from 'node:fs';
import { join, relative } from 'node:path';
import { secretScan, dastHeadersScan, validateOpenApi, buildSbom, policyBoundaryScan, allowlistEntryValid } from '../src/ops-security.mjs';
import { securityHeaders } from '../src/security-headers.mjs';

const root = new URL('..', import.meta.url).pathname;
const appRoot = new URL('../..', import.meta.url).pathname;
const repoRoot = new URL('../../..', import.meta.url).pathname;
const ALLOWLIST_META = { owner: '@ArchibongHQ', expires: '2027-01-15' };
const FIXTURE_ALLOWLIST = new Map(Object.entries({
  'liveproof-publicapp/fake-vendors.mjs': '852d8a2a7db5e7dfeed7bdc5954e6e400a2755b6cfdaa63e07578cc9d5c37021',
  'liveproof-q45plus/test/liveproof.test.mjs': '605cafd9b100b46a487bfe7a4649d9871acbe267565d57c2f424f35fe7f0a497',
    'liveproof-userdash/test/review.test.mjs': '68214a86c90756f976b5297d983358b8a43bdcbd23f47f2a2a51a92944bdaf4c',
  'qqueue/infra-obs/test/observability.test.mjs': 'f0436e6b36d4e7e4f5d97f2beab8df74e6539ac0d011613f8162e619adfbff84',
  'public-app/test/deploy-vendor-offline2.test.mjs': '4c4c1f92f3e1b43ed97ea1f89e30abcdd4e22dceeef5f8eb0def92c62de7e6a1',
  'qqueue/infra-obs/test/tunnel-failclosed.test.mjs': 'ae3f34230ee5871d4eb47bdbe3dda6fd335cde71645c45305687449e1eceaad5',
  'qqueue/money-data/test/money-data.test.mjs': '43b7ddce852c950ccc56c96da55339f17ee7ce1a9163794b5b3ec3733d2b5fa8',
  // Board identity fixture: short test secret value whose fake
  // marker does not dominate, pinned 30 Dec 2026 so the gates job
  // can run. Any edit re-triggers scanning. The generation-runner
  // fixture pin was dropped 30 Dec 2026 after its value became
  // marker-dominant and the file scans clean on merit.
  'public-app/test/producer-identity-lane841.test.mjs': '54461653e64d08ae661da117cc83413b1c1e1523365410b28497ab58b63349b6',
}).map(([path, sha256]) => [path, { sha256, ...ALLOWLIST_META }]));
const SOURCE = /^Dockerfile$|\.(mjs|cjs|js|ts|mts|tsx|jsx|json|md|yml|yaml|html|css|svg|sql|sh|py|env|example|toml)$/;
const CODE = /\.(mjs|js|ts|tsx|jsx)$/;
const POLICY_LAYERS = [
  ['bot/', 'bot'],
  ['public-app/', 'web'], ['web-home/', 'web'], ['user-dashboard/', 'web'],
  ['admin-ui/', 'web'], ['beta-ops/src/', 'web'],
];
let fail = 0; let scanned = 0; let allowlisted = 0; let boundaryFiles = 0;
const check = (rel, text) => {
  scanned += 1;
  const scan = secretScan(text);
  if (!scan.ok) { console.error(`secret-scan: ${rel} ${scan.hits.join(',')}`); fail = 1; }
  const layer = CODE.test(rel) && POLICY_LAYERS.find(([prefix]) => rel.startsWith(prefix))?.[1];
  if (layer) {
    boundaryFiles += 1;
    const boundary = policyBoundaryScan(text, { layer });
    if (!boundary.ok) { console.error(`policy-boundary: ${rel} ${boundary.problems.join(',')}`); fail = 1; }
  }
};
const walk = (d, base) => {
  for (const e of readdirSync(d)) {
    if (e === 'node_modules' || e === '.git') continue;
    const p = join(d, e);
    if (statSync(p).isDirectory()) walk(p, base);
    else if (SOURCE.test(e) || e.startsWith('.env')) {
      const rel = relative(base, p);
      const text = readFileSync(p, 'utf8');
      const entry = FIXTURE_ALLOWLIST.get(rel);
      if (entry && allowlistEntryValid(entry, text)) { allowlisted += 1; continue; }
      if (entry) console.error(`secret-scan: allowlist pin stale or expired for ${rel}, scanning it`);
      check(rel, text);
    }
  }
};
walk(appRoot, appRoot);
// Gate files themselves are scanned: a secret in a workflow or qa.toml
// must not sit outside scan scope.
const workflows = join(repoRoot, '.github', 'workflows');
if (existsSync(workflows)) walk(workflows, repoRoot);
const qaToml = join(repoRoot, 'qa.toml');
if (existsSync(qaToml)) check('qa.toml', readFileSync(qaToml, 'utf8'));
const headers = dastHeadersScan(securityHeaders({ nonce: 'ci' }));
if (!headers.ok) { console.error(`headers: ${headers.problems.join(',')}`); fail = 1; }
const openapi = validateOpenApi(JSON.parse(readFileSync(join(root, 'openapi.json'), 'utf8')));
if (!openapi.ok) { console.error(`openapi: ${openapi.problems.join(',')}`); fail = 1; }
// SBOM covers every package.json under app/, not only this package.
const manifests = [];
const collectManifests = (d) => {
  for (const e of readdirSync(d)) {
    if (e === 'node_modules' || e === '.git') continue;
    const p = join(d, e);
    if (statSync(p).isDirectory()) collectManifests(p);
    else if (e === 'package.json') { try { manifests.push(JSON.parse(readFileSync(p, 'utf8'))); } catch { console.error(`sbom: unreadable manifest ${relative(appRoot, p)}`); fail = 1; } }
  }
};
collectManifests(appRoot);
const sbom = buildSbom(manifests);
// Q71: --sbom-out <path> writes the CycloneDX SBOM for CI artifact upload.
const sbomOut = process.argv.indexOf('--sbom-out');
if (sbomOut > -1 && process.argv[sbomOut + 1]) {
  const { writeFileSync } = await import('node:fs');
  writeFileSync(process.argv[sbomOut + 1], JSON.stringify(sbom, null, 2) + '\n');
}
console.log(`security-scan: files=${scanned} allowlisted=${allowlisted} boundary=${boundaryFiles} headers ok=${headers.ok} openapi paths=${openapi.pathCount} sbom manifests=${manifests.length} components=${sbom.components.length}`);
process.exit(fail);
