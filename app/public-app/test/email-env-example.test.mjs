// Env example completeness for every vendor group: the deploy example
// must name every variable the vendor groups require, or a fresh
// deploy that follows the example lands vendor-misconfigured. Names
// only, never values. The two local Secure Vault helper paths are
// refused in production, so they appear only in a comment, and the
// test-only proof recipient stays out of the example. Optional
// Clarity is named empty, and unwired Metabase stays out.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { VENDOR_SLOTS, validateVendorEnv } from '../local-services.mjs';

const HELPER_PATHS = ['PAYSTACK_HELPER_PATH', 'GEMINI_HELPER_PATH'];

const examplePath = join(
  dirname(fileURLToPath(import.meta.url)), '..', '..', '.env.example');
const allLines = readFileSync(examplePath, 'utf8').split('\n');
const exampleLines = allLines.filter((line) => line && !line.startsWith('#'));
const commentLines = allLines.filter((line) => line.startsWith('#'));

test('env example names every vendor variable exactly once', () => {
  const groups = Object.entries(VENDOR_SLOTS);
  assert.ok(groups.length > 0, 'vendor groups are named');
  for (const [group, names] of groups) {
    for (const name of names) {
      if (HELPER_PATHS.includes(name)) continue;
      const matches = exampleLines.filter((line) => line === `${name}=`);
      assert.equal(matches.length, 1,
        `${name} (${group}) must appear once, names only, in app/.env.example`);
    }
  }
});

test('env example keeps helper paths in a comment only', () => {
  // The helper paths are local Secure Vault routes. Production
  // validation refuses them, so naming them as deploy variables
  // would invite a production misconfiguration. One comment line
  // names both as local-only and production-refused instead.
  for (const name of HELPER_PATHS) {
    assert.ok(!exampleLines.some((line) => line.startsWith(`${name}=`)),
      `${name} must not be a deploy variable in app/.env.example`);
    assert.ok(commentLines.some((line) => line.includes(name)
      && line.includes('local-only') && line.includes('production')),
    `${name} must be named local-only in an app/.env.example comment`);
  }
});

test('env example keeps the test-only proof recipient out', () => {
  // GOAT_TEST_EMAIL is a proof-send recipient for vendor test events,
  // not deploy configuration. Naming it in the example would invite a
  // real address into a file that must stay names only.
  assert.ok(!exampleLines.some((line) => line.startsWith('GOAT_TEST_EMAIL')),
    'GOAT_TEST_EMAIL must not appear in app/.env.example');
});

test('env example names optional Clarity once and keeps Metabase out', () => {
  // Clarity is a wired launch vendor name, optional until the owner
  // creates the project and supplies the identifier, so the example
  // names it empty beside the analytics names. Metabase has no
  // production reader today, so its address and key stay out until
  // a wiring slice brings a real consumer with them together.
  const clarity = exampleLines.filter((line) => line === 'CLARITY_PROJECT_ID=');
  assert.equal(clarity.length, 1,
    'CLARITY_PROJECT_ID must appear once, names only, in app/.env.example');
  for (const name of ['METABASE_URL', 'METABASE_API_KEY']) {
    assert.ok(!allLines.some((line) => line.includes(name)),
      `${name} must stay out of app/.env.example until Metabase is wired`);
  }
});

test('Clarity stays optional for production validation', () => {
  // Recording stays off without the identifier and visitor consent,
  // so absence is a safe honest state. Production requires the
  // Umami pair and never Clarity, and no vendor slot names Clarity,
  // so a deploy without it must still validate clean.
  for (const names of Object.values(VENDOR_SLOTS)) {
    assert.ok(!names.includes('CLARITY_PROJECT_ID'),
      'CLARITY_PROJECT_ID must stay out of the vendor slots');
  }
  const env = {
    NODE_ENV: 'production',
    CLERK_SECRET_KEY: 'x',
    NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_test_x',
    CLERK_WEBHOOK_SECRET: 'x',
    DATABASE_URL: 'postgres://host/db',
    DATABASE_URL_DIRECT: 'postgres://host/db',
    PAYSTACK_SECRET_KEY: 'sk_test_x',
    RESEND_API_KEY: 'x',
    RESEND_FROM: 'sender@example.co',
    UPSTASH_REDIS_REST_URL: 'https://cache.example.co',
    UPSTASH_REDIS_REST_TOKEN: 'x',
    SENTRY_DSN: 'https://key@sentry.example.co/1',
    R2_ACCESS_KEY_ID: 'x',
    R2_SECRET_ACCESS_KEY: 'x',
    R2_BUCKET: 'x',
    R2_ENDPOINT: 'https://storage.example.co',
    UMAMI_URL: 'https://gateway.umami.is',
    UMAMI_WEBSITE_ID: 'x',
    GEMINI_API_KEY: 'x',
  };
  const result = validateVendorEnv(env);
  assert.equal(result.ok, true,
    `production without Clarity must validate, got ${JSON.stringify(result.issues)}`);
});
