// Email env example completeness: the deploy example must name every
// variable the email vendor group requires, or a fresh deploy that
// follows the example lands vendor-misconfigured. Names only, never
// values, and the test-only proof recipient stays out of the example.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { VENDOR_SLOTS } from '../local-services.mjs';

const examplePath = join(
  dirname(fileURLToPath(import.meta.url)), '..', '..', '.env.example');
const exampleLines = readFileSync(examplePath, 'utf8')
  .split('\n')
  .filter((line) => line && !line.startsWith('#'));

test('env example names every email vendor variable exactly once', () => {
  assert.ok(VENDOR_SLOTS.email.length > 0, 'email vendor group is named');
  for (const name of VENDOR_SLOTS.email) {
    const matches = exampleLines.filter((line) => line === `${name}=`);
    assert.equal(matches.length, 1,
      `${name} must appear once, names only, in app/.env.example`);
  }
});

test('env example keeps the test-only proof recipient out', () => {
  // GOAT_TEST_EMAIL is a proof-send recipient for vendor test events,
  // not deploy configuration. Naming it in the example would invite a
  // real address into a file that must stay names only.
  assert.ok(!exampleLines.some((line) => line.startsWith('GOAT_TEST_EMAIL')),
    'GOAT_TEST_EMAIL must not appear in app/.env.example');
});
