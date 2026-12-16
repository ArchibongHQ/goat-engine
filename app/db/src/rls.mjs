// RLS context that survives connection pooling (Q35). Every query batch
// runs in one transaction: SET LOCAL ROLE goat_app plus transaction-local
// set_config, so context dies at COMMIT and cannot leak to the next user
// on a pooled connection. Session-level SET is refused outright.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const APP_ROLES = ['user', 'admin', 'service'];

export function assertNoSessionState(sql) {
  const s = String(sql);
  // Caller statements never set GUCs. The builder emits its own
  // transaction-local context outside the caller list, so any
  // set_config in caller SQL is refused outright: a transaction-local
  // set_config('app.role', 'service', true) escalates just as surely
  // inside the transaction, and concat or cast shapes dodge a
  // false-only pattern. SET and RESET are refused at the start of
  // any statement segment, so comments and a leading SELECT 1; cannot
  // smuggle them. UPDATE ... SET stays allowed.
  if (/"?set_config"?\s*\(/i.test(s))
    throw new Error('session-level state refused: caller SQL may not call set_config');
  for (const segment of s.split(';')) {
    const head = segment.replace(/^(\s|--[^\n]*\n|\/\*[\s\S]*?\*\/)+/, '');
    if (/^(SET|RESET)\b/i.test(head))
      throw new Error('session-level state refused: caller SQL may not SET or RESET');
  }
  return true;
}

export function buildRlsTransaction({ userId, role, statements = [] } = {}) {
  if (!UUID.test(userId || '')) throw new Error('userId must be a uuid for RLS context');
  if (!APP_ROLES.includes(role)) throw new Error(`role must be one of ${APP_ROLES.join(', ')}`);
  for (const st of statements) assertNoSessionState(st.sql);
  return [
    { sql: 'BEGIN', params: [] },
    { sql: 'SET LOCAL ROLE goat_app', params: [] },
    { sql: "SELECT set_config('app.user_id', $1, true)", params: [userId] },
    { sql: "SELECT set_config('app.role', $1, true)", params: [role] },
    ...statements.map((st) => ({ sql: st.sql, params: st.params || [] })),
    { sql: 'COMMIT', params: [] },
  ];
}
