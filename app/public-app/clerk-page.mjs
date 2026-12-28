// Clerk page wiring config. The browser needs the publishable key to
// load ClerkJS; that key is public by design. It is served only when
// it is well formed AND the session route can verify the tokens it
// mints (authorized parties named), so the page never half-works:
// sign-in at Clerk succeeding while the exchange fails closed.
// A secret-shaped or malformed value in the publishable slot is
// never served. Env names only in every refusal, never values.
//
// This module also owns the one Clerk readiness definition. The page
// rule and the vendor rule used to live in two places and could
// disagree with no single record naming both states. clerkReadiness
// computes both, plus overall readiness which needs both, and
// clerkPageConfig and vendorStatus read it. Neither rule changed.
export const CLERK_STRATEGIES = Object.freeze([
  'oauth_google', 'oauth_apple', 'oauth_facebook', 'oauth_x',
  'phone_code', 'username',
]);

// Vendor slots, in the order vendorStatus has always listed them.
export const CLERK_VENDOR_SLOTS = Object.freeze([
  'CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET',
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

// One readiness definition, names and booleans only. pageConfigured
// is the page rule: publishable key well formed and authorized
// parties named. vendorConfigured is the vendor rule: all three
// vendor slots present. configured needs both, so a page that can
// sign in while the vendor side is half wired reads not ready
// overall, with the missing names saying exactly why.
export function clerkReadiness(env = {}) {
  const pk = env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || '';
  const frontendApi = frontendApiFrom(pk);
  const missingPage = [];
  if (!pk) missingPage.push('NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY');
  else if (!frontendApi) missingPage.push('NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY (malformed)');
  if (!String(env.CLERK_AUTHORIZED_PARTIES || '').trim())
    missingPage.push('CLERK_AUTHORIZED_PARTIES');
  const missingVendor = CLERK_VENDOR_SLOTS.filter((name) => !env[name]);
  const pageConfigured = missingPage.length === 0;
  const vendorConfigured = missingVendor.length === 0;
  const missing = [...missingPage,
    ...missingVendor.filter((name) => !missingPage.includes(name))];
  return {
    configured: pageConfigured && vendorConfigured,
    pageConfigured,
    vendorConfigured,
    missingPage,
    missingVendor,
    missing,
    frontendApi: pageConfigured ? frontendApi : null,
  };
}

export function clerkPageConfig(env = {}) {
  const pk = env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || '';
  const readiness = clerkReadiness(env);
  const configured = readiness.pageConfigured;
  return {
    configured,
    // Public key, served to the browser only in the configured state.
    publishableKey: configured ? pk : null,
    frontendApi: readiness.frontendApi,
    strategies: CLERK_STRATEGIES,
    passwordAndEmailCode: 'off',
    missing: readiness.missingPage,
    // Overall readiness beside the page state, so a configured page
    // on a half wired vendor side is visible, never silent.
    readiness: {
      configured: readiness.configured,
      pageConfigured: readiness.pageConfigured,
      vendorConfigured: readiness.vendorConfigured,
      missing: readiness.missing,
    },
    note: configured
      ? 'Sign in with Google, Apple, Facebook, X, phone or username. Password and email codes are off. No KYC at all.'
      : 'Clerk sign-in is not configured on this server yet. Missing env names are listed; values are set through the secure flow, never in chat or code.',
  };
}
