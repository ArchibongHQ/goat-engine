// Shared announcement store. Admin writes, the public app reads
// fresh on each request, so a publish or expire lands on the next
// request with no restart and no push. Same seam shape as the kill
// switches: one path rule, atomic temp file plus rename, corrupt
// state named instead of guessed. The difference: a corrupt file
// holds operator content, so writes refuse rather than overwrite
// it, and readers fail safe to empty, never to stale fallback copy.
import { existsSync, fsyncSync, mkdirSync, openSync, closeSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { randomBytes } from 'node:crypto';

// One path rule for both apps: explicit path wins, else the shared
// local db path with a suffix, else null (fallback list on the
// public app, in-memory rehearsal in admin).
export function announcementsPath(env = {}) {
  if (env.GOAT_ANNOUNCEMENTS_PATH) return env.GOAT_ANNOUNCEMENTS_PATH;
  if (env.GOAT_LOCAL_DB) return `${env.GOAT_LOCAL_DB}.announcements.json`;
  return null;
}

const isDateOrNull = (v) => v === null
  || (typeof v === 'string' && !Number.isNaN(Date.parse(v)));

function validRecord(r) {
  return r && typeof r === 'object' && !Array.isArray(r)
    && typeof r.id === 'string' && r.id.length > 0
    && typeof r.title === 'string' && typeof r.body === 'string'
    && typeof r.publishedAt === 'string'
    && !Number.isNaN(Date.parse(r.publishedAt))
    && isDateOrNull(r.expiresAt ?? null)
    && typeof r.audience === 'string' && r.audience.length > 0
    && (r.createdBy === null || typeof r.createdBy === 'string')
    && isDateOrNull(r.expiredAt ?? null);
}

// Returns { announcements, corrupt?, missing? }. Missing and empty
// are the fallback case. Corrupt is a different case and callers
// must not merge the two.
export function readAnnouncements(path) {
  if (!path || !existsSync(path)) return { announcements: [], missing: true };
  let data;
  try { data = JSON.parse(readFileSync(path, 'utf8')); }
  catch { return { announcements: [], corrupt: true }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)
    || data.version !== 1 || !Array.isArray(data.announcements)
    || !data.announcements.every(validRecord)) {
    return { announcements: [], corrupt: true };
  }
  return { announcements: data.announcements };
}

// Atomic write: temp file in the same folder, then rename. Throws
// on any failure so the caller can refuse without claiming a
// publish that did not persist.
function writeAnnouncements(path, announcements) {
  mkdirSync(dirname(path), { recursive: true });
  const tmp = `${path}.${process.pid}.${randomBytes(4).toString('hex')}.tmp`;
  writeFileSync(tmp, JSON.stringify({ version: 1, announcements }, null, 2));
  const fd = openSync(tmp, 'r'); try { fsyncSync(fd); } finally { closeSync(fd); }
  renameSync(tmp, path);
}

export function makeAnnouncement({ title, body, audience = 'all',
  expiresAt = null, createdBy = null, now = () => new Date() } = {}) {
  const at = now();
  return {
    id: `ann-${at.getTime().toString(36)}-${randomBytes(3).toString('hex')}`,
    title, body,
    publishedAt: at.toISOString(),
    expiresAt: expiresAt ? new Date(expiresAt).toISOString() : null,
    audience, createdBy, expiredAt: null,
  };
}

// Audience values in this build: all, founding, tier:<name> for a
// real paid tier. Beta is refused by name: no cohort source exists
// yet, and accepting it would silently show nobody, or everybody.
export function validateAudience(audience, tierNames = []) {
  if (audience === undefined || audience === null || audience === 'all'
    || audience === 'founding') return { ok: true, audience: audience ?? 'all' };
  if (audience === 'beta') return { ok: false, error: 'audience_not_available' };
  if (typeof audience === 'string' && audience.startsWith('tier:')
    && tierNames.includes(audience.slice(5))) return { ok: true, audience };
  return { ok: false, error: 'audience_not_available' };
}

export function createAnnouncement(path, fields) {
  if (!path) throw new Error('announcements path is not configured');
  const current = readAnnouncements(path);
  if (current.corrupt) throw new Error('announcements store is corrupt');
  const record = makeAnnouncement(fields);
  writeAnnouncements(path, [...current.announcements, record]);
  return record;
}

// Returns { record, changed }, or null for an unknown id. Expiring
// an already expired record is a no-change success, so a double
// tap is harmless. There is no edit, delete or un-expire: a wrong
// announcement is expired and a corrected one published.
export function expireAnnouncement(path, id, { now = () => new Date() } = {}) {
  if (!path) throw new Error('announcements path is not configured');
  const current = readAnnouncements(path);
  if (current.corrupt) throw new Error('announcements store is corrupt');
  const record = current.announcements.find((r) => r.id === id);
  if (!record) return null;
  if (record.expiredAt) return { record, changed: false };
  record.expiredAt = now().toISOString();
  writeAnnouncements(path, current.announcements);
  return { record, changed: true };
}

export function announcementState(record, nowMs = Date.now()) {
  if (record.expiredAt) return 'expired';
  if (record.expiresAt) {
    return Date.parse(record.expiresAt) <= nowMs ? 'expired' : 'scheduled-expiry';
  }
  return 'live';
}

function audienceMatches(audience, { founding = false, tier = null } = {}) {
  if (audience === 'all') return true;
  if (audience === 'founding') return founding === true;
  if (typeof audience === 'string' && audience.startsWith('tier:')) {
    return tier !== null && audience.slice(5) === tier;
  }
  return false;
}

// Public view: newest first, expired filtered out, targeted items
// absent for non-matching callers, and no author, audience or
// expiry internals in the items that leave the server.
export function visibleAnnouncements(records, { nowMs = Date.now(),
  founding = false, tier = null } = {}) {
  return records
    .filter((r) => announcementState(r, nowMs) !== 'expired')
    .filter((r) => audienceMatches(r.audience, { founding, tier }))
    .sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt))
    .map((r) => ({
      id: r.id, date: new Date(Date.parse(r.publishedAt) + 3600e3).toISOString().slice(0, 10), title: r.title, body: r.body, // Lagos (WAT) date, not UTC
    }));
}
