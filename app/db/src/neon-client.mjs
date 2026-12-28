// Neon database adapter, owned by the db layer. The web layer never
// imports this module: a composition root outside public-app creates
// the client and injects it into the vendor clients, so web code
// holds a ready database client and reaches no db module directly
// (PR 429 policy boundary, blocker 2). Keys arrive through env /
// Secure Vault at deploy, never in code, chat or logs. Unconfigured
// fails closed: the labelled local placeholder shape is returned only
// when NEON_LOCAL_PLACEHOLDER=1 is set explicitly outside production,
// so an absent database can never read as success in a deployed
// environment, even with a stray local flag present.
// Tests inject fetchImpl, so no test touches the network.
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
  const placeholder = (detail) => ({ ok: true, mode: 'local-placeholder', kind: 'neon', ...detail });
  const localPlaceholder = () => env.NEON_LOCAL_PLACEHOLDER === '1'
    && env.NODE_ENV !== 'production' && env.GOAT_ENV !== 'production';
  const missing = () => ({ ok: false, mode: 'vendor-error', vendor: 'database',
    reason: 'missing_configuration', rows: [] });
  // SQL over HTTP host rule (lane 4437, proven 18 December 2026): the
  // request goes to the api cell host, for example pooled host
  // ep-example-pooler.c-9.eu-central-1.aws.neon.tech posts to
  // api.c-9.eu-central-1.aws.neon.tech, never to the pooled database
  // host inside DATABASE_URL. A host that is not a Neon endpoint host
  // is malformed config and fails closed with zero network; the
  // connection string itself is never echoed back.
  const sqlHost = () => {
    let u;
    try { u = new URL(env.DATABASE_URL); } catch { return null; }
    if (!/^postgres(ql)?:$/.test(u.protocol)) return null;
    const labels = u.hostname.split('.');
    if (labels.length < 5 || !labels[0].startsWith('ep-')) return null;
    if (labels.slice(-3).join('.') !== 'aws.neon.tech') return null;
    return ['api', ...labels.slice(1)].join('.');
  };
  const malformed = () => ({ ok: false, mode: 'vendor-error', vendor: 'database',
    reason: 'malformed_configuration', rows: [] });

  return {
    // Neon SQL over HTTP. Migration and RLS proof are deploy steps.
    // RLS batch: transaction-local context per statement set, so a
    // pooled Neon connection cannot leak one user into the next.
    async neonRlsQuery({ userId, role, statements } = {}) {
      const batch = buildRlsTransaction({ userId, role, statements });
      if (!env.DATABASE_URL) return localPlaceholder() ? placeholder({ rows: [], statements: batch }) : missing();
      const h = sqlHost(); if (!h) return malformed();
      const { data, error } = await call(`https://${h}/sql`, {
        headers: { 'Neon-Connection-String': env.DATABASE_URL },
        body: { queries: batch.map((st) => ({ query: st.sql, params: st.params })) },
      });
      if (error) return error;
      return { ok: true, mode: 'vendor', rows: data.rows || [], results: data.results || [] };
    },
    async neonQuery(query, params = []) {
      if (!env.DATABASE_URL) return localPlaceholder() ? placeholder({ rows: [] }) : missing();
      const h = sqlHost(); if (!h) return malformed();
      const { data, error } = await call(`https://${h}/sql`, {
        headers: { 'Neon-Connection-String': env.DATABASE_URL }, body: { query, params },
      });
      if (error) return error;
      return { ok: true, mode: 'vendor', rows: data.rows || [] };
    },
  };
}
