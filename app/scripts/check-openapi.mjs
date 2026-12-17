// Q109 CI gate: the public app OpenAPI document must be valid and
// must match the routes server.mjs actually serves, both ways.
// A route added to the server without the contract, or a contract
// route the server dropped, fails here instead of in production.
import { readFileSync } from 'node:fs';
import { buildOpenApi, openApiDrift, PUBLIC_ROUTES } from '../public-app/openapi.mjs';
import { validateOpenApi } from '../beta-ops/src/ops-security.mjs';

export function checkOpenApi(serverSource) {
  const doc = buildOpenApi();
  const valid = validateOpenApi(doc);
  const problems = [...valid.problems, ...openApiDrift(serverSource)];
  return { ok: problems.length === 0, problems, pathCount: valid.pathCount, routeCount: PUBLIC_ROUTES.length };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const source = readFileSync(new URL('../public-app/server.mjs', import.meta.url), 'utf8');
  const r = checkOpenApi(source);
  if (!r.ok) {
    for (const p of r.problems) console.error(`openapi: ${p}`);
    process.exit(1);
  }
  console.log(`openapi: ok paths=${r.pathCount} routes=${r.routeCount} drift=0`);
}
