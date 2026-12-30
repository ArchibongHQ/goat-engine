import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const read = (rel) => readFileSync(join(HERE, rel), 'utf8').replace(/\r\n/g, '\n');
const loadGuard = async () => {
  const file = join(HERE, '../src/auth-routes.js');
  assert.ok(existsSync(file), 'auth route guard module must exist');
  return import(pathToFileURL(file).href);
};

test('unconfigured: sign-in and sign-up refuse by name and expose nothing', async () => {
  const { clerkRouteState } = await loadGuard();
  for (const route of ['sign-in', 'sign-up']) {
    const state = clerkRouteState({}, route);
    assert.equal(state.configured, false);
    assert.equal(state.code, 'clerk_not_configured');
    assert.deepEqual(state.missing, ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_SECRET_KEY']);
    assert.match(state.message, /Clerk is not configured/);
    assert.match(state.message, /NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY/);
    assert.match(state.message, /CLERK_SECRET_KEY/);
    assert.deepEqual(Object.keys(state).sort(), ['code', 'configured', 'message', 'missing']);
  }
});

test('partial configuration still refuses by name with only the missing slot', async () => {
  const { clerkRouteState } = await loadGuard();
  const state = clerkRouteState(
    { NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_test_placeholder_not_a_real_key' },
    'sign-in');
  assert.equal(state.configured, false);
  assert.equal(state.code, 'clerk_not_configured');
  assert.deepEqual(state.missing, ['CLERK_SECRET_KEY']);
  assert.ok(!JSON.stringify(state).includes('pk_test_placeholder'));
});

test('configured with placeholder keys: hand off allowed, values never returned', async () => {
  const { clerkRouteState } = await loadGuard();
  const env = {
    NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_test_placeholder_not_a_real_key',
    CLERK_SECRET_KEY: 'sk_test_placeholder_not_a_real_key',
  };
  for (const route of ['sign-in', 'sign-up']) {
    const state = clerkRouteState(env, route);
    assert.equal(state.configured, true);
    assert.equal(state.code, 'configured');
    assert.deepEqual(state.missing, []);
    assert.ok(!JSON.stringify(state).includes('placeholder_not_a_real_key'));
  }
});

test('unknown auth route refuses by name', async () => {
  const { clerkRouteState } = await loadGuard();
  const state = clerkRouteState({}, 'admin');
  assert.equal(state.configured, false);
  assert.equal(state.code, 'unknown_auth_route');
});

test('pages refuse in place when unconfigured and hand off to Clerk only when configured', () => {
  const signIn = read('../app/sign-in/[[...sign-in]]/page.jsx');
  const signUp = read('../app/sign-up/[[...sign-up]]/page.jsx');
  assert.match(signIn, /clerkRouteState\(process\.env, 'sign-in'\)/);
  assert.match(signIn, /if \(!state\.configured\)/);
  assert.match(signIn, /\{state\.message\}/);
  assert.match(signIn, /<SignIn routing="path" path="\/sign-in" signUpUrl="\/sign-up" \/>/);
  assert.doesNotMatch(signIn, /createStubVerifier|localStorage|password|<input|<form/);
  assert.match(signUp, /clerkRouteState\(process\.env, 'sign-up'\)/);
  assert.match(signUp, /if \(!state\.configured\)/);
  assert.match(signUp, /\{state\.message\}/);
  assert.match(signUp, /<SignUp routing="path" path="\/sign-up" signInUrl="\/sign-in" \/>/);
  assert.doesNotMatch(signUp, /createStubVerifier|localStorage|password|<input|<form/);
});

test('root layout and proxy render unconfigured without Clerk', () => {
  const layout = read('../app/layout.jsx');
  // Provider and header controls exist only behind the key check,
  // and the unconfigured branch returns children before it.
  assert.match(layout, /const publishableKey = process\.env\.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY\?\.trim\(\);/);
  assert.match(layout, /if \(!publishableKey\) \{\s*return \(<html lang="en"><body>\{children\}<\/body><\/html>\);/);
  assert.ok(layout.indexOf('if (!publishableKey)') < layout.indexOf('<ClerkProvider'),
    'unconfigured branch must precede ClerkProvider');
  assert.match(layout, /<ClerkProvider\s+publishableKey=\{publishableKey\} signInUrl="\/sign-in" signUpUrl="\/sign-up">/);
  assert.doesNotMatch(layout, /CLERK_SECRET/);
  const proxy = read('../proxy.js');
  assert.match(proxy, /process\.env\.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY\?\.trim\(\)/);
  assert.match(proxy, /process\.env\.CLERK_SECRET_KEY\?\.trim\(\)/);
  assert.match(proxy, /export default configured \? clerkMiddleware\(\) : \(\) => NextResponse\.next\(\);/);
});
