// Analytics consent state, one owner.
//
// Lane 4504 found the gap this module closes at the state layer:
// the Clarity loader reads a stored analytics consent value that
// nothing writes, and Umami server tracking takes a consent flag
// that no caller passes. Counting and recording are separate
// scopes here, because aggregate counting and session recording
// are different intrusions and the ruling between them is still
// pending with the owner, with counsel on the legal words.
//
// Rules that hold whatever the ruling becomes:
// - Unknown never counts as granted, for either scope.
// - Recording consent cannot be granted while the recording
//   ruling is pending or ruled off. Denying recording is always
//   allowed. A stored recording grant stops counting the moment
//   the ruling is no longer on.
// - The legacy stored value under the existing key reads as
//   counting only. It never grants recording, because nobody
//   wrote that value through the product and its meaning for
//   recording was never ruled.
// - Corrupt, hostile, or throwing storage reads as unknown and
//   never as granted. A failed write names its failure instead
//   of reading as success.
//
// This module wires no caller. The Clarity loader, the public
// page script, the Umami track caller, and any banner or
// settings toggle are later wiring slices after the consent
// model is ruled. No legal text lives here.

export const ANALYTICS_CONSENT_KEY = 'goatAnalyticsConsent';

const STATES = new Set(['unknown', 'granted', 'denied']);
const VERSION = 1;

function unknownState() {
  return { counting: 'unknown', recording: 'unknown', updatedAt: null };
}

function validTimestamp(value) {
  return typeof value === 'string'
    && Number.isFinite(Date.parse(value))
    && new Date(value).toISOString() === value;
}

// Parse a stored value into a consent state. Anything that is
// not the legacy word or a well formed versioned shape reads as
// unknown for both scopes, so a hand edited or corrupt value can
// never manufacture a grant.
export function parseAnalyticsConsent(raw) {
  if (raw === 'granted' || raw === 'denied') {
    return { counting: raw, recording: 'unknown', updatedAt: null };
  }
  if (typeof raw !== 'string' || !raw) return unknownState();
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return unknownState();
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return unknownState();
  }
  if (parsed.v !== VERSION
    || !STATES.has(parsed.counting)
    || !STATES.has(parsed.recording)
    || !validTimestamp(parsed.updatedAt)) {
    return unknownState();
  }
  return {
    counting: parsed.counting,
    recording: parsed.recording,
    updatedAt: parsed.updatedAt,
  };
}

export function serializeAnalyticsConsent(state) {
  const safe = parseAnalyticsConsent(JSON.stringify({
    v: VERSION,
    counting: state?.counting,
    recording: state?.recording,
    updatedAt: state?.updatedAt,
  }));
  return JSON.stringify({
    v: VERSION,
    counting: safe.counting,
    recording: safe.recording,
    updatedAt: safe.updatedAt,
  });
}

function baseState(state) {
  return state && STATES.has(state.counting) && STATES.has(state.recording)
    ? { counting: state.counting, recording: state.recording, updatedAt: state.updatedAt ?? null }
    : unknownState();
}

// Every change carries a caller supplied time. An invalid time
// refuses by name, because a state without a valid time cannot
// round trip through storage and must not read as saved.
function withScope(state, scope, value, at) {
  const base = baseState(state);
  if (!validTimestamp(at)) {
    return { ok: false, reason: 'consent_timestamp_invalid', state: base };
  }
  return {
    ok: true,
    state: { counting: base.counting, recording: base.recording, [scope]: value, updatedAt: at },
  };
}

// Grant or deny aggregate counting. The caller supplies the time
// so the stored shape stays deterministic in tests.
export function setCountingConsent(state, granted, at) {
  return withScope(state, 'counting', granted ? 'granted' : 'denied', at);
}

// Grant or deny session recording. A grant needs the recording
// ruling to be on. While the ruling is pending, or ruled off,
// the grant refuses by name and the state is returned unchanged
// apart from normalising a malformed input. Denying is always
// allowed, because withdrawal must never wait on a ruling.
export function setRecordingConsent(state, granted, at, recordingRuling) {
  if (!granted) {
    return withScope(state, 'recording', 'denied', at);
  }
  if (recordingRuling !== 'on') {
    const base = baseState(state);
    return {
      ok: false,
      reason: recordingRuling === 'off'
        ? 'recording_ruling_off' : 'recording_ruling_pending',
      state: base,
    };
  }
  return withScope(state, 'recording', 'granted', at);
}

// Withdrawal denies counting at once and clears any recording
// grant in the same write, so one visitor action stops both.
export function withdrawAnalyticsConsent(state, at) {
  const denied = setCountingConsent(state, false, at);
  if (!denied.ok) return denied;
  return withScope(denied.state, 'recording', 'denied', at);
}

export function canCount(state) {
  return state?.counting === 'granted';
}

// Recording needs both the visitor grant and the ruling on, so a
// ruling change stops recording even where a grant is stored.
export function canRecord(state, recordingRuling) {
  return recordingRuling === 'on' && state?.recording === 'granted';
}

// Read through an injected storage object, the browser local
// storage shape. Any failure reads as unknown, never granted.
export function readAnalyticsConsent(storage) {
  try {
    if (!storage || typeof storage.getItem !== 'function') return unknownState();
    return parseAnalyticsConsent(storage.getItem(ANALYTICS_CONSENT_KEY));
  } catch {
    return unknownState();
  }
}

// Write through the same injected storage. Failure is named,
// never silent success, so a caller cannot tell a visitor their
// choice was saved when it was not.
export function writeAnalyticsConsent(storage, state) {
  try {
    if (!storage || typeof storage.setItem !== 'function') {
      return { ok: false, reason: 'consent_storage_write_failed' };
    }
    storage.setItem(ANALYTICS_CONSENT_KEY, serializeAnalyticsConsent(state));
    return { ok: true };
  } catch {
    return { ok: false, reason: 'consent_storage_write_failed' };
  }
}
