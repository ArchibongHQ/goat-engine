// Sign-in and sign-up route guard. The routes hand off to Clerk's
// own components only when Clerk is configured; otherwise they
// refuse in place by name and expose nothing. Env names only:
// values are never returned, rendered or logged. Session
// verification stays in app/auth/src/clerk-session.js; this is
// the configuration check in front of Clerk's hosted UI, not a
// second auth path.
const REQUIRED = ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_SECRET_KEY'];

export function clerkRouteState(env = process.env, route = 'sign-in') {
  if (route !== 'sign-in' && route !== 'sign-up') {
    return {
      configured: false,
      code: 'unknown_auth_route',
      missing: [],
      message: 'Unknown auth route.',
    };
  }
  const missing = REQUIRED.filter( // rule-map: D34 effect=filter
    (name) => typeof env?.[name] !== 'string' || env[name].trim() === '');
  if (missing.length) {
    const label = route === 'sign-in' ? 'Sign in' : 'Sign up';
    return {
      configured: false,
      code: 'clerk_not_configured',
      missing,
      message: `${label} is not available: Clerk is not configured `
        + `(missing ${missing.join(', ')}).`,
    };
  }
  return { configured: true, code: 'configured', missing: [], message: '' };
}
