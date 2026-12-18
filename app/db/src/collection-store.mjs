// B60 durable store adapter seam for lifecycle, Code Hub, challenge
// and support state. One async contract, three backends:
//
//   list(domain)        -> rows, cloned, sorted by id
//   put(domain, row)    -> upsert one row by row.id
//   remove(domain, id)  -> delete one row, true when it existed
//
// Backends: memory (tests), local file (the same JSON document the
// local db already keeps, other collections preserved), and Neon
// (migration 0003 tables, one jsonb doc per row). Callers pick a
// backend once at the composition root and never change again when
// Neon reconnects at deploy. No key, no network and no send happen
// here: the Neon backend only talks through an injected client, and
// an unconfigured client fails closed instead of pretending a write
// landed. Table and collection names come from the frozen registry
// below, never from caller input, and every value travels as a
// bound parameter.
import {
  closeSync, fsyncSync, mkdirSync, openSync, readFileSync, renameSync, writeSync,
} from 'node:fs';
import { dirname } from 'node:path';
import { randomBytes } from 'node:crypto';

export const DURABLE_DOMAINS = Object.freeze({
  lifecycle: Object.freeze({ localKey: 'lifecycleAlerts', table: 'lifecycle_alerts', ownerField: 'userId' }),
  codeHub: Object.freeze({ localKey: 'codeHubEntries', table: 'code_hub_entries', ownerField: 'submitterId' }),
  challenge: Object.freeze({ localKey: 'challengeEntries', table: 'challenge_entries', ownerField: 'userId' }),
  support: Object.freeze({ localKey: 'supportThreads', table: 'support_threads', ownerField: 'userId' }),
});

const MAX_ROW_BYTES = 262144;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const fail = (code, detail) => {
  const e = new Error(`${code}: ${detail}`);
  e.code = code;
  return e;
};

function domainOf(domain) {
  const spec = DURABLE_DOMAINS[domain];
  if (!spec) throw fail('durable_store_unknown_domain', String(domain));
  return spec;
}

function checkRow(domain, row) {
  const spec = domainOf(domain);
  if (!row || typeof row !== 'object' || Array.isArray(row))
    throw fail('durable_store_bad_row', 'row must be an object');
  if (typeof row.id !== 'string' || row.id.length < 1 || row.id.length > 200)
    throw fail('durable_store_bad_row', 'row.id must be a string of 1 to 200 chars');
  const owner = row[spec.ownerField];
  if (typeof owner !== 'string' || owner.length < 1 || owner.length > 200)
    throw fail('durable_store_bad_row', `row.${spec.ownerField} must be a string of 1 to 200 chars`);
  let json;
  try { json = JSON.stringify(row); } catch { throw fail('durable_store_bad_row', 'row is not JSON serialisable'); }
  if (json.length > MAX_ROW_BYTES)
    throw fail('durable_store_bad_row', `row exceeds ${MAX_ROW_BYTES} bytes`);
  return { spec, owner, json };
}

const byId = (rows) => [...rows].sort((a, b) => String(a.id).localeCompare(String(b.id)));

// Shared in-process store for tests. Rows are cloned in and out.
export function createMemoryCollectionStore() {
  const data = new Map(Object.keys(DURABLE_DOMAINS).map((d) => [d, new Map()]));
  return {
    mode: 'memory',
    async list(domain) { domainOf(domain); return byId([...data.get(domain).values()]).map((r) => structuredClone(r)); },
    async put(domain, row) { checkRow(domain, row); data.get(domain).set(row.id, structuredClone(row)); return structuredClone(row); },
    async remove(domain, id) { domainOf(domain); return data.get(domain).delete(id); },
  };
}

// Local file backend over the existing local db JSON document. A
// missing file starts empty; a torn or wrong-shape file fails
// closed and is left untouched, same rule as createLocalDb. Writes
// are atomic replaces that preserve every other collection.
// shortcut: read, mutate, write with no cross-process lock suits the
// one localhost writer; the Neon backend is the concurrency answer.
export function createFileCollectionStore(path) {
  if (!path) throw new TypeError('createFileCollectionStore needs a path');
  const readDoc = () => {
    let raw;
    try { raw = readFileSync(path, 'utf8'); } catch (e) {
      if (e.code === 'ENOENT') return {};
      throw fail('durable_store_corrupt', `unreadable store file (${e.code || 'read_error'})`);
    }
    let parsed;
    try { parsed = JSON.parse(raw); } catch { throw fail('durable_store_corrupt', 'store file is not valid JSON'); }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
      throw fail('durable_store_corrupt', 'store file shape is not an object');
    return parsed;
  };
  const rowsOf = (doc, spec) => {
    const rows = doc[spec.localKey] ?? [];
    if (!Array.isArray(rows))
      throw fail('durable_store_corrupt', `collection ${spec.localKey} is not an array`);
    return rows;
  };
  const writeDoc = (doc) => {
    mkdirSync(dirname(path), { recursive: true });
    const tmp = `${path}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'w', 0o600);
    try { writeSync(fd, JSON.stringify(doc, null, 2)); fsyncSync(fd); } finally { closeSync(fd); }
    renameSync(tmp, path);
    const dirFd = openSync(dirname(path), 'r');
    try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
  };
  return {
    mode: 'local-file',
    async list(domain) {
      const spec = domainOf(domain);
      return byId(rowsOf(readDoc(), spec)).map((r) => structuredClone(r));
    },
    async put(domain, row) {
      const { spec } = checkRow(domain, row);
      const doc = readDoc();
      const rows = rowsOf(doc, spec).filter((r) => r?.id !== row.id);
      rows.push(structuredClone(row));
      doc[spec.localKey] = rows;
      writeDoc(doc);
      return structuredClone(row);
    },
    async remove(domain, id) {
      const spec = domainOf(domain);
      const doc = readDoc();
      const rows = rowsOf(doc, spec);
      const kept = rows.filter((r) => r?.id !== id);
      if (kept.length === rows.length) return false;
      doc[spec.localKey] = kept;
      writeDoc(doc);
      return true;
    },
  };
}

// Neon backend. Runs as the service role through the RLS batch, so
// forced row security on the 0003 tables binds every statement.
// serviceUserId is the service context uuid from deploy config; it
// is not a secret and never a subscriber id. An unconfigured client
// answers local-placeholder: that is a hard failure here, never a
// silent success, so state cannot look saved when nothing was.
export function createNeonCollectionStore({ client, serviceUserId } = {}) {
  if (!client || typeof client.neonRlsQuery !== 'function')
    throw new TypeError('createNeonCollectionStore needs a client with neonRlsQuery');
  if (!UUID.test(serviceUserId || ''))
    throw fail('durable_store_not_configured', 'serviceUserId must be a uuid');
  const run = async (sql, params) => {
    const r = await client.neonRlsQuery({
      userId: serviceUserId, role: 'service', statements: [{ sql, params }],
    });
    if (!r || r.mode === 'local-placeholder' || r.ok === false)
      throw fail('durable_store_not_configured', 'database client is not configured');
    // Batch shape: BEGIN, SET LOCAL ROLE, two set_config, ours, COMMIT.
    const own = Array.isArray(r.results) ? r.results[4] : null;
    return own?.rows ?? r.rows ?? [];
  };
  return {
    mode: 'neon',
    async list(domain) {
      const spec = domainOf(domain);
      const rows = await run(`SELECT doc FROM ${spec.table} ORDER BY id`, []);
      return rows.map((r) => (typeof r.doc === 'string' ? JSON.parse(r.doc) : r.doc));
    },
    async put(domain, row) {
      const { spec, owner, json } = checkRow(domain, row);
      await run(
        `INSERT INTO ${spec.table} (id, owner_id, doc) VALUES ($1, $2, $3::jsonb) `
        + 'ON CONFLICT (id) DO UPDATE SET owner_id = EXCLUDED.owner_id, '
        + 'doc = EXCLUDED.doc, updated_at = now()',
        [row.id, owner, json]);
      return structuredClone(row);
    },
    async remove(domain, id) {
      const spec = domainOf(domain);
      if (typeof id !== 'string' || !id)
        throw fail('durable_store_bad_row', 'id must be a non-empty string');
      const rows = await run(`DELETE FROM ${spec.table} WHERE id = $1 RETURNING id`, [id]);
      return rows.length > 0;
    },
  };
}

// One selector for the composition root: Neon when a client and its
// service context are wired, the local file when a path is set,
// memory otherwise. A client without a service context is a wiring
// error, not a quiet downgrade to memory.
export function createDurableStore({ path = null, client = null, serviceUserId = null } = {}) {
  if (client) return createNeonCollectionStore({ client, serviceUserId });
  if (path) return createFileCollectionStore(path);
  return createMemoryCollectionStore();
}
