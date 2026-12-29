// Lane 4893: lane 4885 security blockers. Codes enumeration
// counts every iteration, own plus inherited, and fails
// closed past a named total bound. Generated time is an ISO
// timestamp shape only, never free text with controls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFromCodes, sanitizeBoardPayload }
  from '../board-product/src/index.js';

const board = (over = {}) => boardFromCodes(
  { date: '2026-12-28', codes: { steady_5: 'ABC123' }, slips: [],
    ...over });

test('inherited enumerable flood refuses by name, fast', () => {
  const proto = {};
  for (let i = 0; i < 200000; i++) proto['inh_' + i] = 'TEST20'; // rule-map: D26 effect=eligibility
  const codes = Object.create(proto);
  codes.steady_5 = 'ABC123';
  const start = Date.now();
  assert.throws(() => board({ codes }), /too many codes/);
  assert.ok(Date.now() - start < 3000,
    'enumeration must stop at the total bound');
});

test('few inherited keys beside honest codes still serve', () => {
  const codes = Object.create({ inherited_note: 'TEST20' });
  codes.steady_5 = 'ABC123';
  const r = board({ codes }).categories
    .find((x) => x.category === 'steady_5');
  assert.equal(r.code, 'ABC123');
  assert.match(r.loadUrl, /shareCode=ABC123/);
});

test('generated time refuses controls and bidi, reads null', () => {
  for (const generated_at_utc of [
    '2026-12-28T06:00:00Z\ninjected',
    '2026-12-28T06:00:00Z\u202Eevil',
    '2026-12-28 06:00:00',
    'not a time',
    '2026-99-99T99:99:99Z',
  ]) {
    const b = board({ generated_at_utc });
    assert.equal(b.generatedAt, null, generated_at_utc);
    assert.ok(!JSON.stringify(b).includes('\u202E'));
  }
});

test('honest ISO generated times stay unchanged', () => {
  for (const generated_at_utc of ['2026-12-28T06:00:00Z',
    '2026-12-16T03:36:08.658586+00:00',
    '2026-12-28T07:00:00+01:00']) {
    assert.equal(board({ generated_at_utc }).generatedAt,
      generated_at_utc);
  }
});

test('sanitize generatedAt refuses bidi and newline', () => {
  const out = sanitizeBoardPayload({ date: '2026-12-28',
    generatedAt: '2026-12-28T06:00:00Z\u202Eevil', slips: [] });
  assert.equal(out.generatedAt, null);
  const honest = sanitizeBoardPayload({ date: '2026-12-28',
    generatedAt: '2026-12-28T06:00:00Z', slips: [] });
  assert.equal(honest.generatedAt, '2026-12-28T06:00:00Z');
});
