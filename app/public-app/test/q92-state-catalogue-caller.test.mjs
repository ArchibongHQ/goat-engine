// Q92, 19 Dec 2026: the state catalogue reaches the slip view a
// subscriber already uses. Void, postponed and expired code states
// carry plain copy, a reference slot and the best free next action.
// Localhost and branch proof only. Strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { viewSlip, renderStateNotice } from '../slip-tools.mjs';
import { STATES } from '../../qqueue/ux-eng-legal/src/states.mjs';

const leg = (game, extra = {}) =>
  ({ game, market: '1x2', selection: 'Home', odds: 2, ...extra });

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('every catalogue state renders copy, reference slot and next action', () => {
  const keys = Object.keys(STATES);
  assert.ok(keys.length >= 15);
  for (const key of keys) {
    const notice = renderStateNotice(key, 'REF-Q92-1');
    assert.equal(notice.state, key);
    assert.ok(notice.title.length > 0, key);
    assert.ok(notice.next.length > 0, key);
    assert.equal(notice.reference, 'REF-Q92-1');
    assert.match(notice.footer, /Reference: REF-Q92-1/);
    assert.ok(!notice.title.includes('\u2014'), key);
    assert.ok(!notice.next.includes('\u2014'), key);
  }
});

test('unknown state fails closed to a plain message, never a blank', () => {
  const notice = renderStateNotice('mystery_state', 'REF-Q92-2');
  assert.ok(notice.title.length > 0);
  assert.ok(notice.next.length > 0);
  assert.match(notice.footer, /REF-Q92-2/);
  const noRef = renderStateNotice('void_leg');
  assert.equal(noRef.reference, null);
  assert.match(noRef.footer, /Reference:/);
});

test('slip view wires void, postponed and expired code copy with reference', () => {
  const r = viewSlip({
    code: 'TEST01',
    bookmaker: 'SportyBet',
    referenceId: 'REF-Q92-3',
    codeIssuedAt: '2020-01-01T00:00:00Z',
    legs: [
      leg('Arsenal v Chelsea', { status: 'void' }),
      leg('Liverpool v Everton', { status: 'postponed' }),
      leg('Inter v Roma', { status: 'scheduled' }),
    ],
  });
  assert.equal(r.ok, true);
  assert.deepEqual(r.stateNotices.map((n) => n.state),
    ['void_leg', 'postponed', 'code_expired']);
  assert.equal(r.stateNotices[0].game, 'Arsenal v Chelsea');
  assert.equal(r.stateNotices[1].game, 'Liverpool v Everton');
  for (const notice of r.stateNotices) {
    assert.ok(notice.title.length > 0);
    assert.ok(notice.next.length > 0);
    assert.match(notice.footer, /REF-Q92-3/);
  }
  const text = r.lines.join('\n');
  assert.match(text, /voided/i);
  assert.match(text, /postponed/i);
  assert.match(text, /expired/i);
  assert.match(text, /Reference: REF-Q92-3/);
});

test('fresh code and clean legs add no state notice, bad inputs refuse', () => {
  const fresh = viewSlip({
    code: 'TEST01',
    codeIssuedAt: new Date().toISOString(),
    legs: [leg('Arsenal v Chelsea', { status: 'scheduled' })],
  });
  assert.equal(fresh.ok, true);
  assert.deepEqual(fresh.stateNotices, []);
  assert.equal(viewSlip({ referenceId: 'bad ref!', legs: [leg('A v B')] }).reason,
    'reference_invalid');
  assert.equal(viewSlip({ codeIssuedAt: 'soon', legs: [leg('A v B')] }).reason,
    'code_issued_at_invalid');
});

test('route: slip view over HTTP carries the state notices', async () => {
  const res = await fetch(base + '/api/slip/view', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      code: 'TEST01',
      referenceId: 'REF-Q92-4',
      codeIssuedAt: '2020-01-01T00:00:00Z',
      legs: [leg('Arsenal v Chelsea', { status: 'cancelled' })],
    }),
  });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.deepEqual(body.stateNotices.map((n) => n.state),
    ['void_leg', 'code_expired']);
  assert.match(body.lines.join('\n'), /Reference: REF-Q92-4/);
});
