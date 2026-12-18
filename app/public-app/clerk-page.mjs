// Clerk page wiring config. The browser needs the publishable key to
// load ClerkJS; that key is public by design. It is served only when
// it is well formed AND the session route can verify the tokens it
// mints (authorized parties named), so the page never half-works:
// sign-in at Clerk succeeding while the exchange fails closed.
// A secret-shaped or malformed value in the publishable slot is
// never served. Env names only in every refusal, never values.
export const CLERK_STRATEGIES = Object.freeze([
  'oauth_google', 'oauth_apple', 'oauth_facebook', 'oauth_x',
  'phone_code', 'username',
]);

function frontendApiFrom(pk) {
  const m = /^pk_(test|live)_([A-Za-z0-9+/=_-]+)$/.exec(pk || '');
  if (!m) return null;
  try {
    const host = Buffer.from(m[2], 'base64').toString('utf8').replace(/\$$/, '');
    return /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/i.test(host) && host.includes('.')
      ? host.toLowerCase() : null;
  } catch { return null; }
}

export function clerkPageConfig(env = {}) {
  const pk = env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || '';
  const frontendApi = frontendApiFrom(pk);
  const missing = [];
  if (!pk) missing.push('NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY');
  else if (!frontendApi) missing.push('NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY (malformed)');
  if (!String(env.CLERK_AUTHORIZED_PARTIES || '').trim())
    missing.push('CLERK_AUTHORIZED_PARTIES');
  const configured = missing.length === 0;
  return {
    configured,
    // Public key, served to the browser only in the configured state.
    publishableKey: configured ? pk : null,
    frontendApi: configured ? frontendApi : null,
    strategies: CLERK_STRATEGIES,
    passwordAndEmailCode: 'off',
    missing,
    note: configured
      ? 'Sign in with Google, Apple, Facebook, X, phone or username. Password and email codes are off. No KYC at all.'
      : 'Clerk sign-in is not configured on this server yet. Missing env names are listed; values are set through the secure flow, never in chat or code.',
  };
}
