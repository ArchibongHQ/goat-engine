// Shared feature-flag store. Admin writes, the public app reads
// fresh on each gated request, so a toggle lands on the next
// request. Separate file from the kill switches, same shape, so a
// kill toggle and a flag toggle can never overwrite each other.
// Built surfaces default on for everyone, so wiring the flags
// changes nothing for subscribers on day one. Unbuilt surfaces
// default dark. A missing file means those seeded defaults. A
// corrupt or wrong-shape file means every flag off: a broken
// control file must never silently enable anything. An unknown
// name reads off. A kill switch beats a flag at the call site.
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

export const FLAG_COHORTS = Object.freeze(['founding-first', 'beta', 'all', 'dark']);

const seed = (enabled, cohort, rolloutPercent) => Object.freeze({
  enabled, owner: 'unassigned-local',
  expiresAt: '2027-01-15T00:00:00.000Z', cohort, rolloutPercent,
});

export const FLAG_DEFAULTS = Object.freeze({
  conversion: seed(true, 'all', 100),
  'llm-chat': seed(true, 'all', 100),
  'corners-shadow': seed(false, 'dark', 0),
  challenge: seed(true, 'all', 100),
  'code-hub': seed(true, 'all', 100),
  loyalty: seed(true, 'all', 100),
  'telegram-parity': seed(false, 'dark', 0),
  payments: seed(true, 'all', 100),
  'feeling-lucky': seed(false, 'dark', 0),
});

export const FLAG_NAMES = Object.freeze(Object.keys(FLAG_DEFAULTS));

// One path rule for both apps: explicit path wins, else the shared
// local db path with a suffix, else null (defaults, in-memory admin).
export function featureFlagPath(env = {}) {
  if (env.GOAT_FEATURE_FLAGS_PATH) return env.GOAT_FEATURE_FLAGS_PATH;
  if (env.GOAT_LOCAL_DB) return `${env.GOAT_LOCAL_DB}.feature-flags.json`;
  return null;
}

const defaults = () => Object.fromEntries(
  FLAG_NAMES.map((name) => [name, { name, ...FLAG_DEFAULTS[name] }]));

const allOff = () => Object.fromEntries(FLAG_NAMES.map((name) => [name, {
  name, ...FLAG_DEFAULTS[name], enabled: false, cohort: 'dark', rolloutPercent: 0,
}]));

function validRecord(row) {
  return row && typeof row === 'object' && !Array.isArray(row)
    && typeof row.enabled === 'boolean'
    && typeof row.owner === 'string' && row.owner.trim() !== ''
    && typeof row.expiresAt === 'string'
    && !Number.isNaN(new Date(row.expiresAt).getTime())
    && FLAG_COHORTS.includes(row.cohort)
    && Number.isFinite(row.rolloutPercent)
    && row.rolloutPercent >= 0 && row.rolloutPercent <= 100;
}

// Returns { flags: { name: record }, source, corrupt? } where
// source is missing, file or corrupt. Unknown names in the file
// are ignored. A known name with a broken record fails closed.
export function readFeatureFlags(path) {
  if (!path || !existsSync(path)) return { flags: defaults(), source: 'missing' };
  let data;
  try { data = JSON.parse(readFileSync(path, 'utf8')); }
  catch { return { flags: allOff(), source: 'corrupt', corrupt: true }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)
    || data.version !== 1
    || !data.flags || typeof data.flags !== 'object'
    || Array.isArray(data.flags)) {
    return { flags: allOff(), source: 'corrupt', corrupt: true };
  }
  const out = defaults();
  for (const name of FLAG_NAMES) {
    const row = data.flags[name];
    if (row === undefined) continue;
    if (!validRecord(row)) return { flags: allOff(), source: 'corrupt', corrupt: true };
    out[name] = {
      name, enabled: row.enabled, owner: row.owner,
      expiresAt: new Date(row.expiresAt).toISOString(),
      cohort: row.cohort, rolloutPercent: row.rolloutPercent,
    };
  }
  return { flags: out, source: 'file' };
}

// One decision for every read point. Caller carries userId when
// signed in, founding when a founding member, and now for tests.
// Beta reads off for everyone until a beta cohort source is wired.
export function isFlagEnabled(state, name, caller = {}) {
  if (!Object.hasOwn(FLAG_DEFAULTS, name)) return false;
  const flag = state?.flags?.[name];
  if (!flag || !flag.enabled || flag.cohort === 'dark' || flag.cohort === 'beta') return false;
  const now = caller.now ? new Date(caller.now).getTime() : Date.now();
  if (new Date(flag.expiresAt).getTime() <= now) return false;
  if (flag.cohort === 'founding-first' && !caller.founding) return false;
  if (!caller.userId) return flag.cohort === 'all' && flag.rolloutPercent >= 100;
  if (flag.rolloutPercent >= 100) return true;
  if (flag.rolloutPercent <= 0) return false;
  const bucket = createHash('sha256').update(`${name}:${caller.userId}`).digest()
    .readUInt32BE(0) % 100;
  return bucket < flag.rolloutPercent;
}

// Evaluated booleans only, for GET /api/flags. No owner, expiry
// or cohort detail leaves the server.
export function evaluateFlags(state, caller = {}) {
  return Object.fromEntries(FLAG_NAMES.map((name) => [name, isFlagEnabled(state, name, caller)]));
}

// Atomic write: temp file in the same folder, then rename. Throws
// on any failure so the caller can refuse without flipping state.
// Writing over a corrupt file starts from the seeded defaults, so
// one admin write is the fix for a broken store.
export function writeFeatureFlag(path, name, record) {
  if (!path) throw new Error('feature flag path is not configured');
  if (!Object.hasOwn(FLAG_DEFAULTS, name)) throw new Error(`unknown flag: ${name}`);
  if (!validRecord(record)) throw new Error(`invalid flag record: ${name}`);
  const state = readFeatureFlags(path);
  const flags = state.corrupt ? defaults() : state.flags;
  flags[name] = {
    name, enabled: record.enabled, owner: record.owner.trim(),
    expiresAt: new Date(record.expiresAt).toISOString(),
    cohort: record.cohort, rolloutPercent: record.rolloutPercent,
  };
  mkdirSync(dirname(path), { recursive: true });
  const tmp = `${path}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify({ version: 1, flags }, null, 2));
  renameSync(tmp, path);
  return { flags, source: 'file' };
}

// Convenience for gated paths: fresh read, one name.
export function flagEnabled(path, name, caller = {}) {
  return isFlagEnabled(readFeatureFlags(path), name, caller);
}
