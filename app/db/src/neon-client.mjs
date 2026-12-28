// Neon database adapter, owned by the db layer. The web layer never
// imports this module: a composition root outside public-app creates
// the client and injects it into the vendor clients, so web code
// holds a ready database client and reaches no db module directly
// (PR 429 policy boundary, blocker 2). Keys arrive through env /
// Secure Vault at deploy, never in code, chat or logs. Unconfigured
// fails closed by name and makes no network call; an explicit local
// placeholder flag outside production keeps a labelled shape that is
// still ok false, never a successful empty query. Tests inject
// fetchImpl, so no test touches the network.
import { buildRlsTransaction } from './rls.mjs';

export function createNeonDatabaseClient({ env = process.env, fetchImpl = globalThis.fetch, timeoutMs = 10000 } = {}) {
  // Time bounded like every other vendor call: a hung database must
  // fail closed in seconds, never hold a request or the drain open.
  // A vendor failure settles as a vendor-error shape, never a throw;
  // callers already treat ok false as a hard failure.
  const call = async (url, { headers = {}, body } = {}) => {
    try {
      const res = await fetchImpl(url, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body), signal: AbortSignal.timeout(timeoutMs) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { error: { ok: false, mode: 'vendor-error', vendor: 'database', reason: 'vendor_unavailable', status: res.status, rows: [] } };
      return { data };
    } catch {
      return { error: { ok: false, mode: 'vendor-error', vendor: 'database', reason: 'vendor_unavailable', status: null, rows: [] } };
    }
  };
  // Placeholder honesty: no database is never a successful query.
  // Absent config fails closed as missing_configuration. The explicit
  // NEON_LOCAL_PLACEHOLDER=1 flag keeps a labelled local shape with
  // ok false, and production naming wins over the flag.
  const production = env.NODE_ENV === 'production' || env.GOAT_ENV === 'production';
  const placeholder = (detail) => (!production && env.NEON_LOCAL_PLACEHOLDER === '1'
    ? { ok: false, mode: 'local-placeholder', kind: 'neon', reason: 'local_placeholder', ...detail }
    : { ok: false, mode: 'vendor-error', vendor: 'database', reason: 'missing_configuration', ...detail });
  // Malformed config fails closed with zero network; the connection
  // string itself is never echoed back.
  const host = () => {
    try { return new URL(env.DATABASE_URL).host || null; } catch { return null; }
  };
  const malformed = () => ({ ok: false, mode: 'vendor-error', vendor: 'database',
    reason: 'malformed_configuration', rows: [] });

  return {
    // Neon SQL over HTTP. Migration and RLS proof are deploy steps.
    // RLS batch: transaction-local context per statement set, so a
    // pooled Neon connection cannot leak one user into the next.
    async neonRlsQuery({ userId, role, statements } = {}) {
      const batch = buildRlsTransaction({ userId, role, statements });
      if (!env.DATABASE_URL) return placeholder({ rows: [], statements: batch });
      const h = host(); if (!h) return malformed();
      const { data, error } = await call(`https://${h}/sql`, {
        headers: { 'Neon-Connection-String': env.DATABASE_URL },
        body: { queries: batch.map((st) => ({ query: st.sql, params: st.params })) },
      });
      if (error) return error;
      return { ok: true, mode: 'vendor', rows: data.rows || [], results: data.results || [] };
    },
    async neonQuery(query, params = []) {
      if (!env.DATABASE_URL) return placeholder({ rows: [] });
      const h = host(); if (!h) return malformed();
      const { data, error } = await call(`https://${h}/sql`, {
        headers: { 'Neon-Connection-String': env.DATABASE_URL }, body: { query, params },
      });
      if (error) return error;
      return { ok: true, mode: 'vendor', rows: data.rows || [] };
    },
  };
}
