// Builds an OpenAPI 3.1 shaped catalogue from the routes list (Q109).
// Generated, never hand edited. Regenerate with npm run catalogue.
// Served behind admin auth at GET /api/openapi on the admin server (Q109).
import { ROUTES } from "./routes.mjs";

export function buildCatalogue(routes = ROUTES) {
  const paths = {};
  for (const r of routes) {
    if (!r.method || !r.path || !r.summary) throw new Error(`route missing fields: ${JSON.stringify(r)}`);
    paths[r.path] ??= {};
    if (paths[r.path][r.method.toLowerCase()]) throw new Error(`duplicate route ${r.method} ${r.path}`);
    paths[r.path][r.method.toLowerCase()] = {
      summary: r.summary,
      "x-auth": r.auth,
      "x-min-tier": r.tier,
      "x-idempotent": r.idempotent,
      responses: {
        200: { description: "OK" },
        401: { description: "Not signed in" },
        403: { description: "Tier fence or forbidden" },
        429: { description: "Quota or rate limit, honest next action in body" },
      },
    };
  }
  return {
    openapi: "3.1.0",
    info: { title: "GOAT AI internal API catalogue", version: "0.1.0" },
    paths,
  };
}
