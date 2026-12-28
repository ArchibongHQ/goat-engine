import { test } from 'node:test';
import assert from 'node:assert';
import { checkDnsRecords } from '../src/dns-record-checker.js';

const NOW = new Date('2026-12-28T04:00:00Z');
const EXPECTED = [
  { kind: 'spf', host: 'send.oddxg.example', type: 'TXT', value: 'v=spf1 include:amazonses.com ~all' },
  { kind: 'dkim', host: 'resend._domainkey.oddxg.example', type: 'TXT', value: 'v=DKIM1; k=rsa; p=AbC123+/xYz=' },
  { kind: 'dmarc', host: '_dmarc.oddxg.example', type: 'TXT', value: 'v=DMARC1; p=none; rua=mailto:dmarc@oddxg.example' },
];
const READBACK = { resolver: 'public-resolver', readAt: '2026-12-28T03:55:00Z', records: EXPECTED };

test('exact public readback for all three kinds reads ok', () => {
  const r = checkDnsRecords(EXPECTED, READBACK, NOW);
  assert.equal(r.ok, true);
  assert.equal(r.reason, null);
  assert.deepEqual(r.records.map((x) => x.status), ['match', 'match', 'match']);
  assert.equal(r.readAt, READBACK.readAt);
});

test('host case, trailing dot, quotes and extra spaces still match, key case does not', () => {
  const records = [
    { host: 'SEND.oddxg.example.', type: 'txt', value: '"v=spf1  include:amazonses.com ~all"' },
    { host: 'resend._domainkey.oddxg.example.', type: 'TXT', value: 'v=DKIM1; k=rsa; p=AbC123+/xYz=' },
    { host: '_dmarc.oddxg.example', type: 'TXT', value: 'v=DMARC1; p=none; rua=mailto:dmarc@oddxg.example' },
  ];
  assert.equal(checkDnsRecords(EXPECTED, { ...READBACK, records }, NOW).ok, true);
  const lowered = records.map((x, i) => (i === 1 ? { ...x, value: x.value.toLowerCase() } : x));
  const r = checkDnsRecords(EXPECTED, { ...READBACK, records: lowered }, NOW);
  assert.equal(r.ok, false);
  assert.equal(r.records[1].status, 'mismatch');
  assert.equal(r.records[1].host, 'resend._domainkey.oddxg.example');
});

test('missing and mismatched records are named by host, never ok', () => {
  const records = [
    { host: 'send.oddxg.example', type: 'TXT', value: 'v=spf1 -all' },
    { host: 'resend._domainkey.oddxg.example', type: 'TXT', value: EXPECTED[1].value },
  ];
  const r = checkDnsRecords(EXPECTED, { ...READBACK, records }, NOW);
  assert.equal(r.ok, false);
  assert.deepEqual(
    r.records.map((x) => [x.kind, x.host, x.status]),
    [
      ['spf', 'send.oddxg.example', 'mismatch'],
      ['dkim', 'resend._domainkey.oddxg.example', 'match'],
      ['dmarc', '_dmarc.oddxg.example', 'missing'],
    ],
  );
});

test('a second record at the same host and type fails as unexpected', () => {
  const records = [...EXPECTED, { host: '_dmarc.oddxg.example', type: 'TXT', value: 'v=DMARC1; p=reject' }];
  const r = checkDnsRecords(EXPECTED, { ...READBACK, records }, NOW);
  assert.equal(r.ok, false);
  assert.equal(r.records[2].status, 'unexpected');
  const unrelated = [...EXPECTED, { host: 'www.oddxg.example', type: 'TXT', value: 'hello' }];
  assert.equal(checkDnsRecords(EXPECTED, { ...READBACK, records: unrelated }, NOW).ok, true);
});

test('expected set must carry each kind once with a sane shape', () => {
  const cases = [
    [EXPECTED.slice(0, 2), 'expected_kind_missing'],
    [[...EXPECTED, EXPECTED[0]], 'expected_kind_duplicate'],
    [[{ ...EXPECTED[0], kind: 'mx' }, EXPECTED[1], EXPECTED[2]], 'expected_kind_unknown'],
    [[{ ...EXPECTED[0], value: 'include:amazonses.com' }, EXPECTED[1], EXPECTED[2]], 'expected_value_shape'],
    [[EXPECTED[0], EXPECTED[1], { ...EXPECTED[2], host: 'oddxg.example' }], 'expected_host_shape'],
    [[EXPECTED[0], { ...EXPECTED[1], host: 'resend.oddxg.example' }, EXPECTED[2]], 'expected_host_shape'],
    ['nope', 'expected_records_invalid'],
  ];
  for (const [expected, reason] of cases) {
    const r = checkDnsRecords(expected, READBACK, NOW);
    assert.equal(r.ok, false, reason);
    assert.equal(r.reason, reason);
  }
});

test('undated, future or resolver-free readback never reads ok', () => {
  const cases = [
    [{ ...READBACK, resolver: '' }, 'readback_resolver_missing'],
    [{ ...READBACK, readAt: 'not-a-date' }, 'readback_date_invalid'],
    [{ ...READBACK, readAt: '2026-12-29T03:55:00Z' }, 'readback_date_future'],
    [{ ...READBACK, records: 'nope' }, 'readback_records_invalid'],
    [null, 'readback_invalid'],
  ];
  for (const [readback, reason] of cases) {
    const r = checkDnsRecords(EXPECTED, readback, NOW);
    assert.equal(r.ok, false, reason);
    assert.equal(r.reason, reason);
  }
  assert.equal(checkDnsRecords(null, null, NOW).ok, false);
});
