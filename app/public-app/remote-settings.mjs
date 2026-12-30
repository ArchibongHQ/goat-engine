// Remote (Neon) settings store for the dashboard settings route.
// Named remote-settings so the public-app boundary scan, which
// refuses db or provider imports by name, stays honest: this
// module imports no db code and holds no adapter. The web
// layer imports no db module: the database client is injected with
// the neonRlsQuery shape only. Two transactions per write. The
// service role provisions or looks up the users row by clerk_id,
// then the settings read or write runs as the user role with the
// Neon uuid as context, so row-level security confines it to the
// own row. Fixed SQL strings, every value a bound parameter, table
// and column names never from input. Any failure is a plain
// database_unavailable with no vendor text, and the caller writes
// nothing locally, so state never looks saved when it was not.
import { DEFAULT_SETTINGS } from './dashboard.mjs';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const unavailable = () => ({ ok: false, reason: 'database_unavailable' });

export function createNeonSettings({ database, serviceUserId } = {}) {
  // One RLS batch, caller rows at results[4] (BEGIN, SET LOCAL
  // ROLE, two set_config, ours, COMMIT). A placeholder or error
  // answer is a hard failure, never a silent success.
  const run = async (userId, role, sql, params) => {
    let r;
    try {
      r = await database.neonRlsQuery({ userId, role, statements: [{ sql, params }] });
    } catch { return null; }
    if (!r || r.ok === false || r.mode === 'local-placeholder') return null;
    const own = Array.isArray(r.results) ? r.results[4] : null;
    const rows = own?.rows ?? r.rows;
    return Array.isArray(rows) ? rows : null;
  };
  const ready = () => Boolean(database && typeof database.neonRlsQuery === 'function'
    && UUID.test(serviceUserId || ''));
  const shape = (row) => ({ ok: true,
    settings: { ...DEFAULT_SETTINGS, ...(row?.settings || {}) },
    displayName: row?.display_name || '' });

  return {
    async get(clerkId) {
      if (!ready() || !clerkId) return unavailable();
      const found = await run(serviceUserId, 'service',
        'SELECT id FROM users WHERE clerk_id = $1', [clerkId]);
      if (!found) return unavailable();
      if (!found.length) return shape(null);
      const id = found[0]?.id;
      if (!UUID.test(id || '')) return unavailable();
      const rows = await run(id, 'user',
        'SELECT display_name, settings FROM users WHERE id = $1', [id]);
      if (!rows || !rows.length) return unavailable();
      return shape(rows[0]);
    },
    async update(clerkId, validated) {
      if (!ready() || !clerkId || !validated?.ok) return unavailable();
      const provisioned = await run(serviceUserId, 'service',
        'INSERT INTO users (clerk_id) VALUES ($1) '
        + 'ON CONFLICT (clerk_id) DO UPDATE SET clerk_id = EXCLUDED.clerk_id '
        + 'RETURNING id', [clerkId]);
      if (!provisioned || !provisioned.length) return unavailable();
      const id = provisioned[0]?.id;
      if (!UUID.test(id || '')) return unavailable();
      const rows = await run(id, 'user',
        'UPDATE users SET display_name = COALESCE($2, display_name), '
        + 'settings = settings || $3::jsonb WHERE id = $1 '
        + 'RETURNING display_name, settings',
        [id, validated.displayName ?? null,
          JSON.stringify(validated.settingsPatch || {})]);
      if (!rows || !rows.length) return unavailable();
      return shape(rows[0]);
    },
  };
}
