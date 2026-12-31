// Subscriber storage seam.
//
// The public application still builds one in-memory state object for
// identity, trial, referral, entitlement, payment, support, chat and
// audit work. This module is the production boundary under that state:
// every collection is named in a frozen registry, every record carries
// an owner, and a commit replaces the named collections in one Neon
// transaction guarded by an advisory lock and a state version. Money
// and entitlement collections therefore commit with their audit and
// webhook dedupe records, or not at all.
//
// Local development has the same interface and is labelled as local in
// its mode and label. Deployed staging and production refuse local
// storage. No credential is read here: the composition root injects a
// Neon client whose connection string arrived through the environment.
import {
  closeSync, fsyncSync, mkdirSync, openSync, readFileSync, renameSync, writeSync,
} from 'node:fs';
import { dirname } from 'node:path';
import { createHash, randomBytes } from 'node:crypto';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_DOC_BYTES = 2 * 1024 * 1024;
const MAX_SNAPSHOT_BYTES = 25 * 1024 * 1024;
const SYSTEM_OWNER = 'system';
// Only these collections may carry the system owner. Every other
// collection names a real owner, and a missing owner there fails
// closed instead of silently becoming a system record.
const SYSTEM_COLLECTIONS = new Set([
  'webhookEvents', 'exclusionHashes', 'identityTombstones',
  'telegramUpdates', 'paymentsSeenEvents', 'paymentsConfirmCards',
  'localUnknown', 'paymentsUnknown', 'audit', 'paymentsAuditLog',
  'adminRecords', 'adminControls', 'adminAccess', 'adminAgentRepair',
  'adminIncidentQueue', 'adminAutonomousOps', 'adminPaperclipMappings',
]);

const local = (ownerField, idFields = ['id'], extra = {}) => Object.freeze({
  source: 'localDb', ownerField, idFields, ...extra,
});
const pair = (ownerFrom) => Object.freeze({
  source: 'paymentsState', shape: 'pair', ownerFrom,
});
const primitive = (source, ownerFrom = null) => Object.freeze({
  source, shape: 'primitive', ownerFrom,
});

export const SUBSCRIBER_COLLECTIONS = Object.freeze({
  users: local('id'),
  sessions: local('userId', ['tokenHash']),
  checkouts: local('userId', ['reference']),
  entitlements: local('userId', ['userId']),
  webhookEvents: primitive('localDb'),
  audit: local(null, ['id'], { ownerPath: ['detail', 'userId'] }),
  telegramLinkTokens: local('userId', ['tokenHash']),
  dsrRequests: local('userId'),
  exclusionHashes: primitive('localDb'),
  identityTombstones: local(null, ['hash']),
  recoveryRequests: local('userId', ['id', 'reference']),
  usage: local('userId', ['userId', 'day']),
  codeHubEntries: local('submitterId'),
  challengeEntries: local('userId'),
  bankrollEntries: local('userId'),
  chatJobs: local('userId'),
  founding: local('userId', ['userId']),
  historyEvents: local('userId', []),
  lifecycleAlerts: local('userId'),
  referrals: local('userId', ['userId', 'code']),
  researchLedger: local('userId', []),
  supportThreads: local('userId'),
  telegramLinkAttempts: local('telegramUserId', ['telegramUserId']),
  telegramLinkCodes: local('userId', ['codeHash']),
  telegramLinks: local('userId', ['userId', 'telegramUserId']),
  telegramUpdates: primitive('localDb'),
  trackingWatches: local('userId'),
  trials: local('userId', ['userId']),
  localUnknown: Object.freeze({ source: 'localDb', shape: 'unknown' }),

  paymentsCheckouts: pair('value.userId'),
  paymentsEntitlements: pair('key'),
  paymentsSeenEvents: primitive('paymentsState'),
  paymentsMismatches: Object.freeze({
    source: 'paymentsState', shape: 'object', ownerField: 'userId', idFields: ['reference'],
  }),
  paymentsAuditLog: Object.freeze({
    source: 'paymentsState', shape: 'object', ownerField: 'userId', idFields: [],
  }),
  paymentsUsage: pair('key-prefix'),
  paymentsConfirmCards: pair(null),
  paymentsCreditedBoards: primitive('paymentsState', 'value-prefix'),
  paymentsDisputes: pair('key'),
  paymentsUnknown: Object.freeze({ source: 'paymentsState', shape: 'unknown' }),

  adminAudit: Object.freeze({
    source: 'admin', shape: 'object', ownerField: 'actorId', idFields: ['id'],
  }),
  adminRecords: Object.freeze({ source: 'admin', shape: 'singleton' }),
  adminControls: Object.freeze({ source: 'admin', shape: 'singleton' }),
  // Remaining administrator stores. Each keeps the exact whole store
  // document the administrator already used on disk, as one singleton
  // row, so no new table or migration is needed. The collection name
  // fits the existing subscriber_records length check.
  adminAccess: Object.freeze({ source: 'admin', shape: 'singleton' }),
  adminAgentRepair: Object.freeze({ source: 'admin', shape: 'singleton' }),
  adminIncidentQueue: Object.freeze({ source: 'admin', shape: 'singleton' }),
  adminAutonomousOps: Object.freeze({ source: 'admin', shape: 'singleton' }),
  adminPaperclipMappings: Object.freeze({ source: 'admin', shape: 'singleton' }),
});

const ADMIN_SINGLETONS = Object.freeze([
  'adminRecords', 'adminControls', 'adminAccess', 'adminAgentRepair',
  'adminIncidentQueue', 'adminAutonomousOps', 'adminPaperclipMappings',
]);

const PAYMENTS_FIELDS = Object.freeze({
  paymentsCheckouts: 'checkouts',
  paymentsEntitlements: 'entitlements',
  paymentsSeenEvents: 'seenEvents',
  paymentsMismatches: 'mismatches',
  paymentsAuditLog: 'auditLog',
  paymentsUsage: 'usage',
  paymentsConfirmCards: 'confirmCards',
  paymentsCreditedBoards: 'creditedBoards',
  paymentsDisputes: 'disputes',
});

const fail = (code, detail) => {
  const error = new Error(`${code}: ${detail}`);
  error.code = code;
  return error;
};

const clone = (value) => structuredClone(value);
const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = (value) => (value === null || value === undefined ? '' : String(value));
const boundedId = (value) => {
  const raw = text(value);
  if (raw.length >= 1 && raw.length <= 200) return raw;
  return createHash('sha256').update(raw).digest('hex');
};

function ownerFromDoc(spec, doc, name = '') {
  const systemAllowed = SYSTEM_COLLECTIONS.has(name)
    || spec.shape === 'singleton' || spec.shape === 'unknown';
  const missing = () => {
    if (systemAllowed) return SYSTEM_OWNER;
    throw fail('subscriber_storage_owner_missing',
      `${name || 'collection'} record has no owner identity`);
  };
  if (!isObject(doc)) return missing();
  if (spec.shape === 'pair') {
    if (spec.ownerFrom === 'key') return text(doc.key) || missing();
    if (spec.ownerFrom === 'key-prefix') return text(doc.key).split('|')[0] || missing();
    if (spec.ownerFrom === 'value.userId') return text(doc.value?.userId) || missing();
    return missing();
  }
  if (spec.shape === 'primitive') {
    if (spec.ownerFrom === 'value-prefix') return text(doc.value).split('|')[0] || missing();
    return missing();
  }
  if (spec.ownerPath) {
    let value = doc;
    for (const key of spec.ownerPath) value = value?.[key];
    return text(value) || missing();
  }
  if (spec.ownerField) {
    return text(doc[spec.ownerField] ?? doc.actor ?? doc.userId) || missing();
  }
  return missing();
}

function recordIdFor(spec, row, ordinal) {
  if (spec.shape === 'pair') return boundedId(row[0]);
  if (spec.shape === 'primitive') return boundedId(row);
  if (spec.shape === 'singleton') return 'singleton';
  if (spec.shape === 'unknown') return boundedId(row.key);
  const parts = (spec.idFields || [])
    .map((field) => row?.[field])
    .filter((value) => value !== null && value !== undefined && String(value) !== '');
  if (parts.length) return boundedId(parts.join('|'));
  const hash = createHash('sha256').update(JSON.stringify(row)).digest('hex').slice(0, 32);
  return `${hash}-${ordinal}`;
}

function docFor(spec, row) {
  if (spec.shape === 'pair') return { key: row[0], value: clone(row[1]) };
  if (spec.shape === 'primitive') return { value: clone(row) };
  if (spec.shape === 'singleton') return { value: clone(row) };
  return clone(row);
}

function recordsFor(name, rows) {
  const spec = SUBSCRIBER_COLLECTIONS[name];
  if (!spec) throw fail('subscriber_storage_unknown_collection', name);
  if (!Array.isArray(rows)) {
    throw fail('subscriber_storage_bad_snapshot', `${name} must be an array`);
  }
  const seen = new Map();
  return rows.map((row, ordinal) => {
    const doc = docFor(spec, row);
    if (!isObject(doc)) {
      throw fail('subscriber_storage_bad_snapshot', `${name} row ${ordinal} must be an object`);
    }
    let recordId = recordIdFor(spec, row, ordinal);
    const count = seen.get(recordId) || 0;
    seen.set(recordId, count + 1);
    if (count) recordId = boundedId(`${recordId}#${ordinal}`);
    return { recordId, ownerId: ownerFromDoc(spec, doc, name), ordinal, doc };
  });
}

export function snapshotCollections({
  localDb = {}, paymentsState = null, adminState = null,
} = {}) {
  if (!isObject(localDb)) {
    throw fail('subscriber_storage_bad_snapshot', 'localDb must be an object');
  }
  const collections = {};
  const unknown = [];
  // Name every local collection in every commit, including empty
  // ones. Otherwise deleting the last row, or deleting a collection
  // from memory, would leave the old Neon rows alive.
  for (const [name, spec] of Object.entries(SUBSCRIBER_COLLECTIONS)) {
    if (spec.source === 'localDb' && name !== 'localUnknown') {
      collections[name] = recordsFor(name, localDb[name] ?? []);
    }
  }
  for (const [name, rows] of Object.entries(localDb)) {
    const spec = SUBSCRIBER_COLLECTIONS[name];
    if (!spec || spec.source !== 'localDb' || name === 'localUnknown') {
      unknown.push({ key: name, value: clone(rows) });
    }
  }
  collections.localUnknown = recordsFor('localUnknown', unknown);
  if (paymentsState !== null) {
    if (!isObject(paymentsState)) {
      throw fail('subscriber_storage_bad_snapshot', 'paymentsState must be an object or null');
    }
    for (const [collection, field] of Object.entries(PAYMENTS_FIELDS)) {
      collections[collection] = recordsFor(collection, paymentsState[field] ?? []);
    }
    const knownFields = new Set(Object.values(PAYMENTS_FIELDS));
    const unknownPayments = Object.entries(paymentsState)
      .filter(([field]) => !knownFields.has(field))
      .map(([key, value]) => ({ key, value: clone(value) }));
    collections.paymentsUnknown = recordsFor('paymentsUnknown', unknownPayments);
  }
  if (adminState !== null) {
    if (!isObject(adminState)) {
      throw fail('subscriber_storage_bad_snapshot', 'adminState must be an object or null');
    }
    collections.adminAudit = recordsFor('adminAudit', adminState.adminAudit ?? []);
    for (const name of ADMIN_SINGLETONS) {
      collections[name] = recordsFor(name,
        adminState[name] == null ? [] : [adminState[name]]);
    }
  }
  validateCollections(collections);
  return collections;
}

function rowFromRecord(spec, record) {
  const doc = typeof record.doc === 'string' ? JSON.parse(record.doc) : record.doc;
  if (spec.shape === 'pair') return [doc.key, clone(doc.value)];
  if (spec.shape === 'primitive' || spec.shape === 'singleton') return clone(doc.value);
  return clone(doc);
}

export function stateFromCollections(collections = {}) {
  validateCollections(collections);
  const localDb = {};
  let paymentsState = null;
  const adminState = {
    adminAudit: [], adminRecords: null, adminControls: null,
    adminAccess: null, adminAgentRepair: null, adminIncidentQueue: null,
    adminAutonomousOps: null, adminPaperclipMappings: null,
  };
  for (const [name, records] of Object.entries(collections)) {
    const spec = SUBSCRIBER_COLLECTIONS[name];
    const rows = [...records]
      .sort((a, b) => a.ordinal - b.ordinal)
      .map((record) => rowFromRecord(spec, record));
    if (name === 'localUnknown') {
      for (const row of rows) localDb[row.key] = row.value;
    } else if (spec.source === 'localDb') {
      localDb[name] = rows;
    } else if (spec.source === 'paymentsState') {
      paymentsState ||= {
        version: 1, checkouts: [], entitlements: [], seenEvents: [], mismatches: [],
        auditLog: [], usage: [], confirmCards: [], creditedBoards: [], disputes: [],
      };
      if (name === 'paymentsUnknown') {
        for (const row of rows) paymentsState[row.key] = row.value;
      } else {
        paymentsState[PAYMENTS_FIELDS[name]] = rows;
      }
    } else if (spec.source === 'admin') {
      adminState[name] = spec.shape === 'singleton' ? (rows[0] ?? null) : rows;
    }
  }
  return { localDb, paymentsState, adminState };
}

export function validateCollections(collections) {
  if (!isObject(collections)) {
    throw fail('subscriber_storage_bad_snapshot', 'collections must be an object');
  }
  let total = 0;
  for (const [name, records] of Object.entries(collections)) {
    const spec = SUBSCRIBER_COLLECTIONS[name];
    if (!spec) throw fail('subscriber_storage_unknown_collection', name);
    if (!Array.isArray(records)) {
      throw fail('subscriber_storage_bad_snapshot', `${name} records must be an array`);
    }
    if (spec.shape === 'singleton') {
      // A singleton collection holds exactly the one store document
      // in a value envelope, or nothing. Anything else is poisoned
      // state. Reading the first row or a missing envelope as empty
      // would silently delete stored administrator state on the
      // next commit, so validation refuses it by name.
      if (records.length > 1) {
        throw fail('subscriber_storage_bad_snapshot',
          `${name} singleton holds ${records.length} rows`);
      }
      const only = records[0];
      if (only && (only.recordId !== 'singleton' || only.ordinal !== 0
        || !isObject(only.doc)
        || Object.keys(only.doc).length !== 1
        || !isObject(only.doc.value))) {
        throw fail('subscriber_storage_bad_snapshot',
          `${name} singleton document shape is invalid`);
      }
    }
    const ids = new Set();
    for (const record of records) {
      if (!isObject(record) || !isObject(record.doc)
        || typeof record.recordId !== 'string' || !record.recordId
        || record.recordId.length > 200
        || typeof record.ownerId !== 'string' || !record.ownerId
        || record.ownerId.length > 200
        || !Number.isInteger(record.ordinal) || record.ordinal < 0) {
        throw fail('subscriber_storage_bad_snapshot', `${name} has a malformed record`);
      }
      if (ids.has(record.recordId)) {
        throw fail('subscriber_storage_bad_snapshot', `${name} repeats record ${record.recordId}`);
      }
      ids.add(record.recordId);
      const expectedOwner = ownerFromDoc(spec, record.doc, name);
      if (record.ownerId !== expectedOwner) {
        throw fail(
          'subscriber_storage_owner_mismatch',
          `${name} record ${record.recordId} owner does not match its document`,
        );
      }
      const bytes = Buffer.byteLength(JSON.stringify(record.doc));
      if (bytes > MAX_DOC_BYTES) {
        throw fail('subscriber_storage_bad_snapshot', `${name} record exceeds ${MAX_DOC_BYTES} bytes`);
      }
      total += bytes;
      if (total > MAX_SNAPSHOT_BYTES) {
        throw fail('subscriber_storage_bad_snapshot', `snapshot exceeds ${MAX_SNAPSHOT_BYTES} bytes`);
      }
    }
  }
  return collections;
}

export function resolveSubscriberStorageConfig(env = process.env) {
  const deployedSignals = [env.GOAT_ENV, env.NODE_ENV]
    .map((value) => String(value || '').trim().toLowerCase());
  const deployed = deployedSignals.some((value) => [
    'production', 'prod',
  ].includes(value));
  const requested = String(env.GOAT_STORAGE_MODE || '').trim().toLowerCase();
  if (requested && !['neon', 'local-development'].includes(requested)) {
    throw fail('subscriber_storage_bad_mode', 'GOAT_STORAGE_MODE must be neon or local-development');
  }
  const mode = requested || (deployed || env.DATABASE_URL ? 'neon' : 'local-development');
  if (mode === 'local-development') {
    if (deployed) {
      throw fail(
        'subscriber_storage_local_forbidden_in_deployed_mode',
        'production must use Neon subscriber storage',
      );
    }
    if (env.GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH) {
      return {
        mode: 'local-development-file',
        label: 'Local development file only',
        path: env.GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH,
      };
    }
    return { mode: 'local-development-memory', label: 'Local development memory only' };
  }
  if (env.GOAT_LOCAL_DB || env.GOAT_PAYMENTS_STORE_PATH
    || env.GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH) {
    throw fail(
      'subscriber_storage_local_path_forbidden_with_neon',
      'remove local database and payments paths when Neon storage is selected',
    );
  }
  if (!env.DATABASE_URL || !UUID.test(env.GOAT_DB_SERVICE_USER_ID || env.GOAT_SERVICE_USER_ID || '')) {
    throw fail(
      'subscriber_storage_neon_not_configured',
      'DATABASE_URL and a uuid GOAT_DB_SERVICE_USER_ID are required for Neon storage',
    );
  }
  return {
    mode: 'neon',
    label: 'Neon subscriber storage',
    serviceUserId: env.GOAT_DB_SERVICE_USER_ID || env.GOAT_SERVICE_USER_ID,
  };
}

function normaliseLoadedRows(rows) {
  const collections = {};
  for (const row of rows || []) {
    const name = row.collection;
    if (!SUBSCRIBER_COLLECTIONS[name]) {
      throw fail('subscriber_storage_unknown_collection', String(name));
    }
    collections[name] ||= [];
    collections[name].push({
      recordId: row.record_id,
      ownerId: row.owner_id,
      ordinal: Number(row.ordinal),
      doc: typeof row.doc === 'string' ? JSON.parse(row.doc) : clone(row.doc),
    });
  }
  for (const records of Object.values(collections)) {
    records.sort((a, b) => a.ordinal - b.ordinal);
  }
  validateCollections(collections);
  return collections;
}

export function createNeonSubscriberStorage({ client, serviceUserId } = {}) {
  if (!client || typeof client.neonRlsQuery !== 'function') {
    throw fail('subscriber_storage_client_required', 'a Neon client with neonRlsQuery is required');
  }
  if (!UUID.test(serviceUserId || '')) {
    throw fail('subscriber_storage_not_configured', 'serviceUserId must be a uuid');
  }
  const run = async (statements) => {
    const result = await client.neonRlsQuery({
      userId: serviceUserId, role: 'service', statements,
    });
    if (!result || result.mode === 'local-placeholder') {
      throw fail('subscriber_storage_not_configured', 'database client is not configured');
    }
    if (result.ok === false) {
      throw fail('subscriber_storage_unavailable', result.reason || 'database query failed');
    }
    const own = Array.isArray(result.results) ? result.results.slice(4, 4 + statements.length) : [];
    if (own.length !== statements.length) {
      throw fail('subscriber_storage_unavailable', 'database batch result shape is incomplete');
    }
    return own.map((entry) => entry?.rows ?? []);
  };
  return {
    mode: 'neon',
    label: 'Neon subscriber storage',
    async loadSnapshot() {
      // One statement, one database snapshot. Reading the version and
      // records in separate statements could pair an old version with
      // newer records when another writer commits between them.
      const [rows] = await run([{
        sql: 'SELECT m.version, COALESCE(jsonb_agg(jsonb_build_object('
          + "'collection', r.collection, 'record_id', r.record_id, "
          + "'owner_id', r.owner_id, 'ordinal', r.ordinal, 'doc', r.doc) "
          + 'ORDER BY r.collection, r.ordinal) FILTER (WHERE r.collection IS NOT NULL), '
          + "'[]'::jsonb) AS records "
          + 'FROM subscriber_state_meta m '
          + 'LEFT JOIN subscriber_records r ON true '
          + 'WHERE m.id = 1 GROUP BY m.version',
        params: [],
      }]);
      if (!rows[0]) {
        throw fail('subscriber_storage_not_configured', 'subscriber state migration is not applied');
      }
      const recordRows = typeof rows[0].records === 'string'
        ? JSON.parse(rows[0].records) : rows[0].records;
      const collections = normaliseLoadedRows(recordRows || []);
      return {
        version: Number(rows[0].version),
        collections,
        state: stateFromCollections(collections),
      };
    },
    async list(collection, { ownerId } = {}) {
      if (!SUBSCRIBER_COLLECTIONS[collection]) {
        throw fail('subscriber_storage_unknown_collection', String(collection));
      }
      if (typeof ownerId !== 'string' || !ownerId) {
        throw fail('subscriber_storage_owner_required', 'list requires an ownerId');
      }
      const [rows] = await run([{
        sql: 'SELECT collection, record_id, owner_id, ordinal, doc FROM subscriber_records '
          + 'WHERE collection = $1 AND owner_id = $2 ORDER BY ordinal',
        params: [collection, ownerId],
      }]);
      const collections = normaliseLoadedRows(rows);
      return (collections[collection] || []).map((record) => clone(record.doc));
    },
    async commitSnapshot({ collections, expectedVersion } = {}) {
      validateCollections(collections);
      if (!Number.isInteger(expectedVersion) || expectedVersion < 0) {
        throw fail('subscriber_storage_bad_snapshot', 'expectedVersion must be a non-negative integer');
      }
      const names = Object.keys(collections);
      const records = names.flatMap((collection) => collections[collection].map((record) => ({
        collection,
        record_id: record.recordId,
        owner_id: record.ownerId,
        ordinal: record.ordinal,
        doc: record.doc,
      })));
      const nextVersion = expectedVersion + 1;
      // The commit identifier is the guard that matters. A stale
      // writer can see the next version after another writer commits,
      // so version alone cannot prove this transaction won the update.
      // Only the transaction that updates the version writes its own
      // identifier, and delete and insert require that exact pair.
      const commitId = randomBytes(16).toString('hex');
      const [, updateRows] = await run([
        {
          sql: "SELECT pg_advisory_xact_lock(hashtext('subscriber_records'))",
          params: [],
        },
        {
          sql: 'UPDATE subscriber_state_meta SET version = version + 1, '
            + 'last_commit_id = $2, updated_at = now() '
            + 'WHERE id = 1 AND version = $1 RETURNING version',
          params: [expectedVersion, commitId],
        },
        {
          sql: 'DELETE FROM subscriber_records '
            + 'WHERE collection = ANY(SELECT jsonb_array_elements_text($1::jsonb)) '
            + 'AND EXISTS (SELECT 1 FROM subscriber_state_meta WHERE id = 1 '
            + 'AND version = $2 AND last_commit_id = $3)',
          params: [JSON.stringify(names), nextVersion, commitId],
        },
        {
          sql: 'INSERT INTO subscriber_records (collection, record_id, owner_id, ordinal, doc) '
            + 'SELECT x.collection, x.record_id, x.owner_id, x.ordinal, x.doc '
            + 'FROM jsonb_to_recordset($1::jsonb) AS x('
            + 'collection text, record_id text, owner_id text, ordinal integer, doc jsonb) '
            + 'WHERE EXISTS (SELECT 1 FROM subscriber_state_meta WHERE id = 1 '
            + 'AND version = $2 AND last_commit_id = $3)',
          params: [JSON.stringify(records), nextVersion, commitId],
        },
      ]);
      if (!updateRows[0]) {
        throw fail(
          'subscriber_storage_version_conflict',
          `expected version ${expectedVersion} is no longer current`,
        );
      }
      return { version: Number(updateRows[0].version) };
    },
  };
}

function createLocalStore({ path = null } = {}) {
  let memory = { version: 0, collections: {} };
  const read = () => {
    if (!path) return clone(memory);
    let raw;
    try { raw = readFileSync(path, 'utf8'); } catch (error) {
      if (error.code === 'ENOENT') return { version: 0, collections: {} };
      throw fail('subscriber_storage_corrupt', `unreadable local storage (${error.code || 'read_error'})`);
    }
    let parsed;
    try { parsed = JSON.parse(raw); } catch {
      throw fail('subscriber_storage_corrupt', 'local storage is not valid JSON');
    }
    if (!isObject(parsed) || !Number.isInteger(parsed.version) || !isObject(parsed.collections)) {
      throw fail('subscriber_storage_corrupt', 'local storage shape is invalid');
    }
    validateCollections(parsed.collections);
    return parsed;
  };
  const write = (state) => {
    if (!path) { memory = clone(state); return; }
    mkdirSync(dirname(path), { recursive: true });
    const tmp = `${path}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'w', 0o600);
    try {
      writeSync(fd, JSON.stringify(state));
      fsyncSync(fd);
    } finally { closeSync(fd); }
    renameSync(tmp, path);
    // Directory fsync is unavailable on Windows (EPERM on a read-only
    // directory handle). POSIX keeps the durability fence.
    if (process.platform !== 'win32') {
      const dirFd = openSync(dirname(path), 'r');
      try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
    }
  };
  return {
    mode: path ? 'local-development-file' : 'local-development-memory',
    label: path ? 'Local development file only' : 'Local development memory only',
    async loadSnapshot() {
      const state = read();
      return {
        version: state.version,
        collections: clone(state.collections),
        state: stateFromCollections(state.collections),
      };
    },
    async list(collection, { ownerId } = {}) {
      if (!SUBSCRIBER_COLLECTIONS[collection]) {
        throw fail('subscriber_storage_unknown_collection', String(collection));
      }
      if (typeof ownerId !== 'string' || !ownerId) {
        throw fail('subscriber_storage_owner_required', 'list requires an ownerId');
      }
      return (read().collections[collection] || [])
        .filter((record) => record.ownerId === ownerId)
        .sort((a, b) => a.ordinal - b.ordinal)
        .map((record) => clone(record.doc));
    },
    async commitSnapshot({ collections, expectedVersion } = {}) {
      validateCollections(collections);
      const current = read();
      if (current.version !== expectedVersion) {
        throw fail(
          'subscriber_storage_version_conflict',
          `expected version ${expectedVersion} is no longer current`,
        );
      }
      const next = {
        version: current.version + 1,
        collections: { ...current.collections, ...clone(collections) },
      };
      write(next);
      return { version: next.version };
    },
  };
}

export function createLocalDevelopmentSubscriberStorage({ path = null } = {}) {
  return createLocalStore({ path });
}

export function createSubscriberStorage({ env = process.env, client = null } = {}) {
  const config = resolveSubscriberStorageConfig(env);
  if (config.mode === 'neon') {
    if (!client) {
      throw fail('subscriber_storage_client_required', 'Neon storage needs an injected client');
    }
    return createNeonSubscriberStorage({ client, serviceUserId: config.serviceUserId });
  }
  return createLocalStore({ path: config.path || null });
}
