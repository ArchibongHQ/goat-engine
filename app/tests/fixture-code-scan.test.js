import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { findBookingCodes, scanApp } from '../scripts/scan-fixture-codes.mjs';

// Split so this guard never commits a real-looking code itself.
const realLooking = 'Q7X' + '2KP';

test('synthetic and technical tokens are allowed', () => {
  assert.deepEqual(findBookingCodes('Lottery TEST40, NONSENIOR TEST01, demo ABC123, SHA256, LADDER_OVER15, LADDER_OVER25'), []);
  assert.equal(findBookingCodes('code ' + 'OVER' + '15 here').length, 1);
  assert.equal(findBookingCodes('code ' + 'OVER' + '25 here').length, 1);
});

test('uppercase category identifier segments are not booking codes', () => {
  assert.deepEqual(findBookingCodes('LADDER_OVER15 STATS_ODDS100 LADDER_OVER25'), []);
  assert.equal(findBookingCodes(`slip_${realLooking}_today`).length, 1);
  assert.equal(findBookingCodes(`CODE_${realLooking}`).length, 1);
  assert.equal(findBookingCodes(`SLIP_${realLooking}`).length, 1);
  assert.equal(findBookingCodes(`OTHER_${realLooking}`).length, 1);
  assert.equal(findBookingCodes('XLADDER_' + 'OVER' + '15').length, 1);
  assert.equal(findBookingCodes('FOO_LADDER_' + 'OVER' + '15').length, 1);
  assert.equal(findBookingCodes('LADDER_' + 'OVER' + '15_EXTRA').length, 1);
});

test('real-looking booking code is rejected in fixture, test and README text', () => {
  for (const text of [`{"code":"${realLooking}"}`, `code: '${realLooking}'`, `Slip code ${realLooking} here`]) {
    assert.equal(findBookingCodes(text).length, 1);
  }
});

test('scanApp flags a planted fixture code without echoing it, and the real app tree is clean', () => {
  const root = mkdtempSync(join(tmpdir(), 'fixture-code-scan-'));
  mkdirSync(join(root, 'board-product', 'fixtures'), { recursive: true });
  writeFileSync(join(root, 'board-product', 'fixtures', 'board.json'), `{"code":"${realLooking}"}\n`);
  writeFileSync(join(root, 'board-product', 'README.md'), 'Synthetic TEST40 and TEST01 only.\n');
  const hits = scanApp(root);
  assert.equal(hits.length, 1);
  assert.match(hits[0].file, /board\.json$/);
  assert.ok(!JSON.stringify(hits).includes(realLooking), 'scanner must never print the code');
  assert.deepEqual(scanApp(new URL('..', import.meta.url).pathname), []);
});
