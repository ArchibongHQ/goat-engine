// Lane 4578: the admin MFA freshness knob must be discoverable in
// app/.env.example and must not drift from the code that reads it.
// Owner ruling 28 December 2026: 5 minutes for admin actions.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const example = readFileSync(new URL('../../.env.example', import.meta.url), 'utf8');
const source = readFileSync(new URL('../src/clerk-session.js', import.meta.url), 'utf8');

test('env example names the admin MFA window exactly once', () => {
  const lines = example.split('\n')
    .filter((l) => l.startsWith('CLERK_ADMIN_MFA_MAX_AGE_MIN='));
  assert.equal(lines.length, 1);
});

test('example value is the ruled default the code falls back to', () => {
  const line = example.split('\n')
    .find((l) => l.startsWith('CLERK_ADMIN_MFA_MAX_AGE_MIN='));
  assert.ok(line, 'entry present');
  const value = line.slice('CLERK_ADMIN_MFA_MAX_AGE_MIN='.length).trim();
  assert.match(value, /^[1-9][0-9]*$/);
  const fallback = source.match(/ADMIN_MFA_DEFAULT_MIN = ([0-9]+)/);
  assert.ok(fallback, 'code default present');
  assert.equal(Number(value), Number(fallback[1]));
  const cap = source.match(/ADMIN_MFA_CAP_MIN = ([0-9]+)/);
  assert.ok(cap, 'code cap present');
  assert.ok(Number(value) >= 1 && Number(value) <= Number(cap[1]));
});

test('code reads the same name the example documents', () => {
  assert.ok(source.includes('env.CLERK_ADMIN_MFA_MAX_AGE_MIN'));
});
