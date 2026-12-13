// Neon preflight: shape-only validation, zero network, never echoes the secret.
// Live connection happens only via the Secure Vault connector route.
export function preflight(env = process.env) {
  const url = env.DATABASE_URL;
  if (!url) return { ok: false, reason: 'missing_database_url' };
  let u;
  try { u = new URL(url); } catch { return { ok: false, reason: 'malformed' }; }
  if (!/^postgres(ql)?:$/.test(u.protocol)) return { ok: false, reason: 'malformed' };
  if (!u.hostname.includes('eu-central-1')) return { ok: false, reason: 'wrong_region' };
  if (u.searchParams.get('sslmode') !== 'require') return { ok: false, reason: 'ssl_required' };
  return { ok: true, pooled: u.hostname.includes('-pooler'), region: 'eu-central-1' };
}
