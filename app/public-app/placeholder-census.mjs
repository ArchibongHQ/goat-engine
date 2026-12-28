// Placeholder census: counts placeholder success sites in app production
// code. A placeholder success site returns a success shape for code that
// is not configured, so a caller branching on ok, queued, tracked or
// captured reads nothing happening as something done. Honesty slices fix
// one vendor at a time. This census freezes every current site by file
// and count, fails on a new site by name, and fails on a removed site
// until the frozen list shrinks in the same change. The list only
// shrinks. A line census cannot see an object split across lines where
// ok true and the placeholder mode sit apart. That limit is named here
// so nobody reads a clean census as proof no placeholder success exists.
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

// Frozen at origin main ffaef12f, 28 December 2026, 23 sites. Lane
// 4558 removed the 12 vendors.mjs sites, lane 4575 removed the 3
// neon-client sites and lane 4581 removed the 3 payments sites,
// leaving 5. Each honesty
// slice that lands removes its sites here in the same change.
export const PLACEHOLDER_CENSUS = Object.freeze({
  'beta-gaps/gaps.mjs': 1,
  'infra-orchestration/core.mjs': 1,
  'liveproof-admin/server.mjs': 1,
  'public-app/local-services.mjs': 1,
  'user-dashboard/server.mjs': 1,
});

const SITE_PATTERNS = [
  // Placeholder helper definition or call. The helper returns ok true,
  // so every call site is a success shape whatever the detail says.
  /\bplaceholder\s*\(/,
  // ok true beside the word placeholder or a mock mode on one line.
  // The wording varies: a placeholder mode, a placeholder checkout
  // address, a placeholder auth label. All read as success.
  /\bok\s*:\s*true\b.*placeholder/i,
  /\bok\s*:\s*true\b.*\bmode\s*:\s*['"]mock['"]/,
  // A mock verify reading as a successful payment.
  /\bstatus\s*:\s*['"]success['"].*\bmode\s*:\s*['"]mock['"]/,
  // Queued true beside the word placeholder, with no ok field at all.
  /\bqueued\s*:\s*true\b.*placeholder/i,
];

function isProductionFile(name) {
  return /\.(?:mjs|js)$/.test(name)
    && !name.includes('.test.')
    && name !== 'placeholder-census.mjs';
}

function walk(dir, root, counts) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (entry.name !== 'node_modules' && entry.name !== 'test') {
        walk(join(dir, entry.name), root, counts);
      }
    } else if (isProductionFile(entry.name)) {
      const path = join(dir, entry.name);
      let sites = 0;
      const text = readFileSync(path, 'utf8');
      // Placeholder calls count only while the file defines the
      // helper returning ok true. Once the helper returns ok false
      // with a named reason, its call sites are honest shapes.
      const helperSuccess = /\bplaceholder\s*=.*\bok\s*:\s*true\b/.test(text);
      for (const line of text.split('\n')) {
        // Full-line comments name the shape, they do not return it.
        if (line.trimStart().startsWith('//')) continue;
        // Queued true beside placeholder counts even with sent false,
        // because queued still reads as accepted. Any other sent false
        // line is honest however ok reads beside it.
        const queued = SITE_PATTERNS[4].test(line);
        if (!queued && /\bsent\s*:\s*false\b/.test(line)) continue;
        const patterns = helperSuccess ? SITE_PATTERNS : SITE_PATTERNS.slice(1);
        // A mock success guarded on the same line by the explicit
        // local mock opt-in is a configured local mode, not a
        // placeholder. An unguarded mock success still counts.
        const guardedMock = /\blocalMock\(\)/.test(line);
        if (!guardedMock && (queued || patterns.some((pattern) => pattern.test(line)))) sites += 1;
      }
      if (sites > 0) counts[relative(root, path).split(sep).join('/')] = sites;
    }
  }
}

// Counts placeholder success sites under rootDir, by file path relative
// to rootDir with forward slashes. Files with no site are absent.
export function scanPlaceholderSuccess(rootDir) {
  const counts = {};
  walk(rootDir, rootDir, counts);
  return Object.fromEntries(Object.entries(counts).sort(([a], [b]) => a.localeCompare(b)));
}

// Compares a fresh scan with the frozen census. Added names files whose
// count grew past the frozen count. Removed names files whose count
// fell below it, so progress must shrink the list to pass.
export function comparePlaceholderCensus(actual, frozen) {
  const added = [];
  const removed = [];
  for (const file of new Set([...Object.keys(actual), ...Object.keys(frozen)])) {
    const now = actual[file] ?? 0;
    const was = frozen[file] ?? 0;
    if (now > was) added.push(file);
    if (now < was) removed.push(file);
  }
  return { added: added.sort(), removed: removed.sort() };
}
