// B22, 18 Dec 2026: conversion wording must match the proven state.
// SportyBet is the source, 6 targets are local shape only, Betway
// conversion is refused with no link offered, 0 live routes proven.
// No both-directions claim and no bookie without a route record.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PROVEN_WORDING, SPIKE_TARGETS } from '../../conversion/src/spike.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const read = (p) => readFileSync(join(root, p), 'utf8');
const TARGETS = ['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet'];
const BANNED = [/8 bookies/i, /Betway by link/i, /Betway is by link/i,
  /Betway works by link/i, /Betway, by link/i, /both directions/i,
  /converts it both ways/i, /Convert to and from/i, /link-only/i,
  /betway-by-link/i, /Link only/i, /PariPesa/i, /Football\.com/i, /Bangbet/i];

function surfaceFiles() {
  // User-facing surfaces only, as the test name says. The
  // conversion README and src are internal probe records and
  // adapter code: they name bookies the adapters talk to and
  // record probe results, which is not a user claim. The user
  // claim stays the proven wording asserted above, and every
  // page a user can read is still scanned for banned claims.
  const files = ['app/web-home/index.html', 'app/public-app/index.html', 'app/support/src/articles.mjs',
    'app/admin-ui/server.mjs',
    'app/public-app/README.md', 'docs/brand/BRAND-KIT.md',
    'docs/goat-prd-final.md'];
  for (const dir of ['app/public-app']) {
    for (const f of readdirSync(join(root, dir))) {
      if (/\.(mjs|js)$/.test(f)) files.push(`${dir}/${f}`);
    }
  }
  return files;
}

test('proven wording names source, 6 local targets, Betway refusal, 0 live', () => {
  assert.deepEqual([...SPIKE_TARGETS], TARGETS);
  assert.match(PROVEN_WORDING, /SportyBet is the source/);
  for (const name of TARGETS) assert.ok(PROVEN_WORDING.includes(name), name);
  assert.match(PROVEN_WORDING, /local shape only/);
  assert.match(PROVEN_WORDING, /Betway.*refused.*no .*link/i);
  assert.match(PROVEN_WORDING, /0 live routes are proven/);
});

test('user-facing repo surfaces carry no unproven conversion claim', () => {
  for (const file of surfaceFiles()) {
    const text = read(file);
    for (const banned of BANNED) {
      assert.ok(!banned.test(text), `${file} matches ${banned}`);
    }
  }
});

test('website names the same 6 local targets and the honest limits', () => {
  const html = read('app/web-home/index.html');
  for (const name of TARGETS) assert.ok(html.includes(name), name);
  assert.match(html, /SportyBet is the source/);
  assert.match(html, /0 live proven conversion routes|0 live routes are proven/);
  assert.match(html, /Betway.*refused/i);
});
