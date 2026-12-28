// Env example completeness for every vendor group: the deploy example
// must name every variable the vendor groups require, or a fresh
// deploy that follows the example lands vendor-misconfigured. Names
// only, never values. The two local Secure Vault helper paths are
// refused in production, so they appear only in a comment, and the
// test-only proof recipient stays out of the example. Dead names
// with no caller stay out too: naming a powerful token nobody reads
// invites it into a fresh deploy for nothing.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { VENDOR_SLOTS } from '../local-services.mjs';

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

test('env example keeps dead Cloudflare token names out', () => {
  // Test-change-reason: lane 4487 slice 1. No app, files or deploy
  // code reads CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID; the
  // backup path uses the registered connector instead. A scoped
  // caller, if one ever joins, names its variable in its own slice.
  for (const name of ['CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID']) {
    assert.ok(!exampleLines.some((line) => line.startsWith(`${name}=`)),
      `${name} has no caller and must not appear in app/.env.example`);
  }
});
