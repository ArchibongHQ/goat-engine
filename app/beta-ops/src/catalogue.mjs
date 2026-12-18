// Builds an OpenAPI 3.1 shaped catalogue from the routes list (Q109).
// Generated, never hand edited. Regenerate with npm run catalogue.
// Served behind admin auth at GET /api/openapi on the admin server (Q109).
//
// Fail closed: a route with a mistyped auth fence, an unknown tier or
// a malformed path must stop the build, never ship in the catalogue
// looking fenced when it is not. Admin paths must carry admin auth
// and webhook paths webhook auth, so a fence cannot drift by typo.
import { ROUTES } from "./routes.mjs";

const METHODS = new Set(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]);
const AUTHS = new Set(["public", "user", "admin", "webhook"]);
const TIERS = new Set(["jjc", "obong-owo", "odogwu"]);
// One leading slash, plain segments, {name} templates with a real name.
const PATH = /^\/(?:[A-Za-z0-9._~-]+|\{[A-Za-z][A-Za-z0-9_]*\})(?:\/(?:[A-Za-z0-9._~-]+|\{[A-Za-z][A-Za-z0-9_]*\}))*$/;

function checkRoute(r, i) {
  const at = `route ${i + 1}`;
  if (!r || typeof r !== "object" || Array.isArray(r)) {
    throw new Error(`${at} must be an object`);
  }
  if (!METHODS.has(r.method)) throw new Error(`${at} method must be a known HTTP method`);
  if (typeof r.path !== "string" || !PATH.test(r.path)) {
    throw new Error(`${at} path must be a plain absolute path`);
  }
  if (typeof r.summary !== "string" || r.summary.trim() === "") {
    throw new Error(`${at} summary must be non-empty text`);
  }
  if (!AUTHS.has(r.auth)) throw new Error(`${at} auth must be public, user, admin or webhook`);
  if (r.path.startsWith("/admin/") && r.auth !== "admin") {
    throw new Error(`${at} admin path must carry admin auth`);
  }
  if (r.auth === "admin" && !r.path.startsWith("/admin/")) {
    throw new Error(`${at} admin auth belongs on an admin path`);
  }
  if (r.path.startsWith("/webhooks/") && r.auth !== "webhook") {
    throw new Error(`${at} webhook path must carry webhook auth`);
  }
  if (r.auth === "webhook" && !r.path.startsWith("/webhooks/")) {
    throw new Error(`${at} webhook auth belongs on a webhook path`);
  }
  if (r.tier !== null && !TIERS.has(r.tier)) {
    throw new Error(`${at} tier must be null or a known tier`);
  }
  if (r.tier !== null && r.auth !== "user") {
    throw new Error(`${at} tier fences user routes only`);
  }
  if (typeof r.idempotent !== "boolean") {
    throw new Error(`${at} idempotent must be true or false`);
  }
}

export function buildCatalogue(routes = ROUTES) {
  if (!Array.isArray(routes) || routes.length === 0) {
    throw new Error("routes must be a non-empty list");
  }
  const paths = {};
  routes.forEach((r, i) => {
    checkRoute(r, i);
    paths[r.path] ??= {};
    const method = r.method.toLowerCase();
    if (Object.hasOwn(paths[r.path], method)) {
      throw new Error(`duplicate route ${r.method} ${r.path}`);
    }
    paths[r.path][method] = {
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
  });
  return {
    openapi: "3.1.0",
    info: { title: "GOAT AI internal API catalogue", version: "0.1.0" },
    paths,
  };
}
