// PERF-004 harness, ready for the final performance pass. It is not
// wired into the app in this baseline lane, so no request path changes.
// The final pass wraps the database call once, tags each request with a
// route name, then reads counts per route and per statement shape. A
// repeated small query per row, the N+1 pattern, shows up as one shape
// whose count grows with row count while the route stays the same.
// Statement shapes strip literal values, so no user data is recorded.
import { AsyncLocalStorage } from 'node:async_hooks';

export function fingerprint(sql) {
  return String(sql)
    .replace(/'(?:[^']|'')*'/g, '?')
    .replace(/\b\d+(?:\.\d+)?\b/g, '?')
    .replace(/\(\s*(?:\?\s*,\s*)+\?\)/g, '(?)')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}

export function createQueryCounter() {
  const context = new AsyncLocalStorage();
  const counts = new Map();
  const record = (route, sql, ms, failed) => {
    const key = `${route} ${fingerprint(sql)}`;
    const row = counts.get(key) || { route, shape: fingerprint(sql), calls: 0, errors: 0, totalMs: 0 };
    row.calls += 1;
    row.errors += failed ? 1 : 0;
    row.totalMs += ms;
    counts.set(key, row);
  };
  return {
    // Run one request or job under a route tag. Concurrent requests keep
    // separate tags through AsyncLocalStorage.
    run(route, fn) {
      return context.run({ route }, fn);
    },
    // Wrap a query function of shape (sql, params) => Promise.
    wrap(queryFn) {
      return async (sql, params) => {
        const route = context.getStore()?.route || 'untagged';
        const started = performance.now();
        try {
          const result = await queryFn(sql, params);
          record(route, sql, performance.now() - started, false);
          return result;
        } catch (error) {
          record(route, sql, performance.now() - started, true);
          throw error;
        }
      };
    },
    snapshot() {
      return [...counts.values()].sort((a, b) => b.calls - a.calls);
    },
    totalCalls(route) {
      return [...counts.values()]
        .filter((row) => !route || row.route === route)
        .reduce((sum, row) => sum + row.calls, 0);
    },
    reset() { counts.clear(); },
  };
}
