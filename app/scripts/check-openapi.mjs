// Q109 CI gate: the public app OpenAPI document must be valid and
// must match the routes server.mjs actually serves, both ways.
// A route added to the server without the contract, or a contract
// route the server dropped, fails here instead of in production.
import { readFileSync, realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { buildOpenApi, openApiDrift, PUBLIC_ROUTES } from '../public-app/openapi.mjs';
import { validateOpenApi } from '../beta-ops/src/ops-security.mjs';

// The drift scan reads single-quoted route literals only. A route
// written with double quotes or a template literal would ship
// undocumented while the gate printed ok, so name it as a problem
// instead of waving it through.
const UNSEEN_ROUTE = /path\s*===\s*["`]|path\.startsWith\(\s*["`]/;

export function checkOpenApi(serverSource) {
  const doc = buildOpenApi();
  const valid = validateOpenApi(doc);
  if (typeof serverSource !== 'string' || serverSource.trim() === '') {
    // Nothing judged is a broken input, never a clean one. Coercing
    // a missing source to text would judge a string nobody served.
    return {
      ok: false,
      problems: [...valid.problems, 'server source missing or empty, refusing to report ok'],
      pathCount: valid.pathCount,
      routeCount: PUBLIC_ROUTES.length,
    };
  }
  const problems = [...valid.problems, ...openApiDrift(serverSource)];
  if (UNSEEN_ROUTE.test(serverSource)) {
    problems.push('server route literal in double quotes or a template literal, drift check cannot see it');
  }
  return { ok: problems.length === 0, problems, pathCount: valid.pathCount, routeCount: PUBLIC_ROUTES.length };
}

// Compare real paths so invoking through a symlink still runs the
// gate. The old file:// string compare exited 0 in silence there,
// which reads as a pass with nothing checked.
const isMain = (() => {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
})();

if (isMain) {
  if (process.argv.length > 2) {
    console.error('usage: node app/scripts/check-openapi.mjs');
    process.exit(2);
  }
  let source;
  try {
    source = readFileSync(new URL('../public-app/server.mjs', import.meta.url), 'utf8');
  } catch (err) {
    console.error(`openapi: cannot read server source (${err.code || err.message})`);
    process.exit(1);
  }
  const r = checkOpenApi(source);
  if (!r.ok) {
    for (const p of r.problems) console.error(`openapi: ${p}`);
    process.exit(1);
  }
  console.log(`openapi: ok paths=${r.pathCount} routes=${r.routeCount} drift=0`);
}
