// Shared kill-switch store. Admin writes, the public app reads fresh
// on each gated request, so a toggle lands on the next request.
// Engaged means the surface is stopped. Built surfaces default open
// so the admin screen matches the running app (coordinator call,
// named in the PR). A missing file means defaults. A corrupt or
// wrong-shape file means every switch engaged: failing open on a
// broken incident control is the one outcome to rule out. An
// unknown name reads engaged. Bundle rows persist here too, so the
// bundle lane inherits state; enforcement there stays parked.
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

export const KILL_SWITCH_DEFAULTS = Object.freeze({
  'bundle:publish': false, 'bundle:serve': false,
  'feature:conversion': false, 'feature:payments': false,
  'feature:llm-chat': false, 'feature:challenge': false,
  'feature:code-hub': false,
  'provider:gemini': false, 'provider:deepseek': false,
});

// One path rule for both apps: explicit path wins, else the shared
// local db path with a suffix, else null (defaults, in-memory admin).
export function killSwitchPath(env = {}) {
  if (env.GOAT_KILL_SWITCH_PATH) return env.GOAT_KILL_SWITCH_PATH;
  if (env.GOAT_LOCAL_DB) return `${env.GOAT_LOCAL_DB}.kill-switches.json`;
  return null;
}

const allEngaged = () => Object.fromEntries(
  Object.keys(KILL_SWITCH_DEFAULTS).map((name) => [name, { engaged: true }]));

// Returns { switches: { name: { engaged, updatedAt, updatedBy, reason } } }.
export function readKillSwitches(path) {
  const defaults = () => ({
    switches: Object.fromEntries(Object.entries(KILL_SWITCH_DEFAULTS)
      .map(([name, engaged]) => [name, { engaged }])),
  });
  if (!path || !existsSync(path)) return defaults();
  let data;
  try { data = JSON.parse(readFileSync(path, 'utf8')); }
  catch { return { switches: allEngaged(), corrupt: true }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)
    || !data.switches || typeof data.switches !== 'object'
    || Array.isArray(data.switches)) {
    return { switches: allEngaged(), corrupt: true };
  }
  const out = defaults();
  for (const name of Object.keys(KILL_SWITCH_DEFAULTS)) {
    const row = data.switches[name];
    if (row === undefined) continue;
    if (!row || typeof row !== 'object' || typeof row.engaged !== 'boolean') {
      return { switches: allEngaged(), corrupt: true };
    }
    out.switches[name] = {
      engaged: row.engaged,
      updatedAt: row.updatedAt ?? null,
      updatedBy: row.updatedBy ?? null,
      reason: row.reason ?? null,
    };
  }
  return out;
}

export function isEngaged(state, name) {
  if (!Object.hasOwn(KILL_SWITCH_DEFAULTS, name)) return true;
  return state?.switches?.[name]?.engaged !== false;
}

// Atomic write: temp file in the same folder, then rename. Throws
// on any failure so the caller can refuse without flipping state.
export function writeKillSwitch(path, name, engaged, { updatedBy, reason, now } = {}) {
  if (!path) throw new Error('kill switch path is not configured');
  if (!Object.hasOwn(KILL_SWITCH_DEFAULTS, name)) {
    throw new Error(`unknown switch: ${name}`);
  }
  if (typeof engaged !== 'boolean') throw new Error('engaged must be boolean');
  const state = readKillSwitches(path);
  state.switches[name] = {
    engaged,
    updatedAt: (now ? now() : new Date()).toISOString(),
    updatedBy: updatedBy ?? null,
    reason: reason ?? null,
  };
  mkdirSync(dirname(path), { recursive: true });
  const tmp = `${path}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify({ switches: state.switches }, null, 2));
  renameSync(tmp, path);
  return state;
}

// Convenience for gated paths: fresh read, one name.
export function switchEngaged(path, name) {
  return isEngaged(readKillSwitches(path), name);
}
