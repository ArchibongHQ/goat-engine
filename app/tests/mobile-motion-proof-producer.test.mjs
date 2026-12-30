// Mobile motion proof producer tests. The producer derives the
// frontend caller artefact from observed capture state only. A
// valid capture proves mobile motion through the real frontend
// caller on a real loaded board; asserted booleans, a desktop
// viewport, a non-touch or sliver viewport, a future, stale or
// non-ISO capture stamp, a wrong head, unrespected reduced
// motion, an unexercised pause control and a missing source each
// refuse by name. No device run, merge, deploy or payment here.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import {
  frontendPreparedHeads,
} from '../public-app/prepared-heads-frontend-caller.mjs';
import {
  MOBILE_MOTION_CAPTURE_SCRIPT, produceMobileMotionProof,
} from '../public-app/mobile-motion-proof-producer.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'mobile-motion-producer-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generation_id: 'gen-mobile',
    generated_at_utc: new Date().toISOString(),
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date,
    verdicts: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05 },
    ],
  }));
  return loadBoard({ dir });
}

const capture = (nowMs) => ({
  head: 'abc1234',
  captured_at: new Date(nowMs).toISOString(),
  source_id: 'local-device-proof',
  viewport: { width: 390, height: 844, touch: true },
  reduced_motion: {
    media_matches: true,
    sampled_animation_names: ['none'],
  },
  pause: {
    before: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
    after: {
      aria_pressed: 'true', label: 'Play motion',
      body_motion_paused: true,
    },
    restored: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
  },
});

test('valid capture produces artefact proving mobile motion', () => {
  const nowMs = Date.now();
  const produced = produceMobileMotionProof(capture(nowMs), {
    expectedHead: 'abc1234', nowMs,
  });
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.viewport_width, 390);
  assert.equal(produced.artefact.viewport_touch, true);
  assert.equal(produced.artefact.reduced_motion_respected, true);
  assert.equal(produced.artefact.motion_pause_exercised, true);

  const board = loadedBoard(lagosToday(nowMs));
  const result = frontendPreparedHeads({
    board,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    expectedHead: 'abc1234',
    expectedMobileProducer: 'mobile-motion-proof-producer',
    expectedMobileSource: 'local-device-proof',
    mobileProof: produced.artefact,
    nowMs,
  });
  assert.equal(result.evidence.mobile_motion, true);
  // Renderer proof stays missing under the 30 Dec 2026
  // analysis bound on the real subscriber bundle; mobile
  // motion itself proves from the produced artefact.
  assert.deepEqual(result.frontend.missing,
    ['featured12_first', 'adopted51_rows']);
  assert.equal(result.spend_allowed, false);
});

test('asserted booleans alone produce nothing', () => {
  const nowMs = Date.now();
  const claimed = produceMobileMotionProof({
    head: 'abc1234',
    captured_at: new Date(nowMs).toISOString(),
    source_id: 'local-device-proof',
    viewport_width: 390,
    reduced_motion_respected: true,
    motion_pause_exercised: true,
  }, { expectedHead: 'abc1234', nowMs });
  assert.equal(claimed.ok, false);
  assert.equal(claimed.reason, 'mobile_capture_asserted_only');
  assert.equal(claimed.artefact, null);
});

test('each broken binding refuses by name', () => {
  const nowMs = Date.now();
  const base = capture(nowMs);
  const cases = [
    [{ ...base, head: 'other999' }, 'mobile_proof_head_mismatch'],
    [{ ...base, captured_at: '2026-12-15T08:00:00.000Z' },
      'mobile_proof_stale'],
    // Four minutes in the future refused: no skew tolerance.
    [{ ...base,
      captured_at: new Date(nowMs + 4 * 60 * 1000).toISOString() },
      'mobile_proof_future'],
    [{ ...base,
      captured_at: new Date(nowMs + 1).toISOString() },
      'mobile_proof_future'],
    [{ ...base, captured_at: '29 Dec 2026 18:00:00 GMT' },
      'mobile_proof_captured_at_invalid'],
    [{ ...base, viewport: { width: 1440, height: 900 } },
      'mobile_proof_viewport_invalid'],
    // A narrowed desktop window is not a mobile device.
    [{ ...base, viewport: { width: 390, height: 844, touch: false } },
      'mobile_proof_viewport_invalid'],
    [{ ...base, viewport: { width: 390, height: 844 } },
      'mobile_proof_viewport_invalid'],
    [{ ...base, viewport: { width: 390, height: 10, touch: true } },
      'mobile_proof_viewport_invalid'],
    [{ ...base, viewport: { width: 390, height: 319, touch: true } },
      'mobile_proof_viewport_invalid'],
    [{ ...base, reduced_motion: {
      media_matches: false, sampled_animation_names: ['none'] } },
      'mobile_capture_reduced_motion_unproven'],
    [{ ...base, reduced_motion: {
      media_matches: true, sampled_animation_names: ['pulse'] } },
      'mobile_capture_reduced_motion_unproven'],
    [{ ...base, reduced_motion: {
      media_matches: true, sampled_animation_names: [] } },
      'mobile_capture_reduced_motion_unproven'],
    [{ ...base, pause: { ...base.pause, after: base.pause.before } },
      'mobile_capture_pause_unproven'],
    [{ ...base, source_id: '' }, 'mobile_proof_source_missing'],
  ];
  for (const [record, reason] of cases) {
    const produced = produceMobileMotionProof(record, {
      expectedHead: 'abc1234', nowMs,
    });
    assert.equal(produced.ok, false, reason);
    assert.equal(produced.reason, reason);
    assert.equal(produced.artefact, null);
  }
});

test('boundary capture at judgement time and minimum height passes', // rule-map: D36 effect=gate
  () => {
    const nowMs = Date.now();
    const base = capture(nowMs);
    const produced = produceMobileMotionProof({
      ...base,
      viewport: { width: 240, height: 320, touch: true },
    }, { expectedHead: 'abc1234', nowMs });
    assert.equal(produced.ok, true);
    assert.equal(produced.artefact.viewport_height, 320);
  });

test('capture script observes page state, never verdicts', () => {
  for (const needle of [
    'innerWidth', 'prefers-reduced-motion: reduce', 'motionPause',
    'animationName', 'aria-pressed', 'motion-paused',
  ]) {
    assert.ok(MOBILE_MOTION_CAPTURE_SCRIPT.includes(needle), needle);
  }
  assert.ok(!MOBILE_MOTION_CAPTURE_SCRIPT
    .includes('reduced_motion_respected'));
  assert.ok(!MOBILE_MOTION_CAPTURE_SCRIPT
    .includes('motion_pause_exercised'));
});
