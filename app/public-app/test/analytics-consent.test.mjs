// Analytics consent state: counting and recording are separate
// scopes, unknown never grants, and recording cannot be granted
// while the recording ruling is pending. Lane 4504 found consent
// read in code with no writer and no consent state reaching Umami.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  ANALYTICS_CONSENT_KEY,
  parseAnalyticsConsent,
  serializeAnalyticsConsent,
  setCountingConsent,
  setRecordingConsent,
  withdrawAnalyticsConsent,
  canCount,
  canRecord,
  readAnalyticsConsent,
  writeAnalyticsConsent,
} from '../analytics-consent.mjs';

const AT = '2026-12-28T04:20:00.000Z';

test('absent or corrupt stored value reads unknown, never granted', () => {
  for (const raw of [null, undefined, '', 'yes', '{"v":99}', 'not json', 42, {}]) {
    const state = parseAnalyticsConsent(raw);
    assert.equal(state.counting, 'unknown', String(raw));
    assert.equal(state.recording, 'unknown', String(raw));
    assert.equal(canCount(state), false);
    assert.equal(canRecord(state, 'on'), false);
  }
});

test('legacy granted value grants counting only, never recording', () => {
  const state = parseAnalyticsConsent('granted');
  assert.equal(state.counting, 'granted');
  assert.equal(state.recording, 'unknown');
  assert.equal(canCount(state), true);
  assert.equal(canRecord(state, 'on'), false);
  const denied = parseAnalyticsConsent('denied');
  assert.equal(denied.counting, 'denied');
  assert.equal(canCount(denied), false);
});

test('counting grant and deny round trip through the stored shape', () => {
  const granted = setCountingConsent(parseAnalyticsConsent(null), true, AT);
  assert.equal(granted.ok, true);
  assert.equal(granted.state.counting, 'granted');
  assert.equal(granted.state.updatedAt, AT);
  const back = parseAnalyticsConsent(serializeAnalyticsConsent(granted.state));
  assert.equal(back.counting, 'granted');
  assert.equal(back.updatedAt, AT);
  const denied = setCountingConsent(granted.state, false, AT);
  assert.equal(denied.state.counting, 'denied');
  assert.equal(canCount(denied.state), false);
});

test('recording grant refuses while the ruling is pending or off', () => {
  const base = parseAnalyticsConsent(null);
  for (const ruling of [undefined, null, 'pending', 'off', 'anything-else']) {
    const result = setRecordingConsent(base, true, AT, ruling);
    assert.equal(result.ok, false, String(ruling));
    assert.match(result.reason, /recording_ruling_(pending|off)/);
    assert.equal(result.state.recording, 'unknown');
    assert.equal(canRecord(result.state, ruling), false);
  }
});

test('recording grant and deny work only under a ruling of on', () => {
  const base = parseAnalyticsConsent(null);
  const granted = setRecordingConsent(base, true, AT, 'on');
  assert.equal(granted.ok, true);
  assert.equal(granted.state.recording, 'granted');
  assert.equal(canRecord(granted.state, 'on'), true);
  // A later ruling change stops recording even with a stored grant.
  assert.equal(canRecord(granted.state, 'pending'), false);
  assert.equal(canRecord(granted.state, 'off'), false);
  const denied = setRecordingConsent(granted.state, false, AT, 'on');
  assert.equal(denied.state.recording, 'denied');
  assert.equal(canRecord(denied.state, 'on'), false);
  // Denying recording is always allowed, ruling or not.
  const denyPending = setRecordingConsent(granted.state, false, AT, 'pending');
  assert.equal(denyPending.ok, true);
  assert.equal(denyPending.state.recording, 'denied');
});

test('withdrawal denies counting and clears any recording grant', () => {
  let state = setCountingConsent(parseAnalyticsConsent(null), true, AT).state;
  state = setRecordingConsent(state, true, AT, 'on').state;
  const withdrawn = withdrawAnalyticsConsent(state, AT);
  assert.equal(withdrawn.ok, true);
  assert.equal(withdrawn.state.counting, 'denied');
  assert.equal(withdrawn.state.recording, 'denied');
  assert.equal(canCount(withdrawn.state), false);
  assert.equal(canRecord(withdrawn.state, 'on'), false);
});

test('hostile stored shape cannot smuggle a grant', () => {
  const raw = JSON.stringify({
    v: 1, counting: 'granted', recording: 'granted', admin: true,
    updatedAt: 'not a date',
  });
  const state = parseAnalyticsConsent(raw);
  assert.equal(state.counting, 'unknown');
  assert.equal(state.recording, 'unknown');
  const okRaw = JSON.stringify({
    v: 1, counting: 'granted', recording: 'denied', updatedAt: AT,
  });
  const okState = parseAnalyticsConsent(okRaw);
  assert.equal(okState.counting, 'granted');
  assert.equal(okState.recording, 'denied');
  assert.equal(okState.admin, undefined);
});

test('a change without a valid time refuses by name', () => {
  const base = parseAnalyticsConsent(null);
  for (const at of [undefined, null, 'not a date', 42]) {
    const result = setCountingConsent(base, true, at);
    assert.equal(result.ok, false, String(at));
    assert.equal(result.reason, 'consent_timestamp_invalid');
    assert.equal(result.state.counting, 'unknown');
  }
  assert.equal(withdrawAnalyticsConsent(base, 'nope').ok, false);
});

test('storage read and write fail closed and name failures', () => {
  const store = new Map();
  const storage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, v),
  };
  const state = setCountingConsent(parseAnalyticsConsent(null), true, AT).state;
  assert.equal(writeAnalyticsConsent(storage, state).ok, true);
  assert.ok(store.has(ANALYTICS_CONSENT_KEY));
  assert.equal(readAnalyticsConsent(storage).counting, 'granted');

  const throwing = {
    getItem: () => { throw new Error('blocked'); },
    setItem: () => { throw new Error('quota'); },
  };
  assert.equal(readAnalyticsConsent(throwing).counting, 'unknown');
  const failed = writeAnalyticsConsent(throwing, state);
  assert.equal(failed.ok, false);
  assert.equal(failed.reason, 'consent_storage_write_failed');
  assert.equal(readAnalyticsConsent(null).counting, 'unknown');
  assert.equal(writeAnalyticsConsent(null, state).ok, false);
});
