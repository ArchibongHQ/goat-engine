// Mobile motion proof producer for the prepared-heads contract.
// Purpose: turn a raw device capture record into the bound artefact
// the frontend caller consumes, deriving every claim from observed
// page state. Asserted booleans in the capture are ignored: a record
// that only claims reduced motion or pause success produces nothing.
//
// How a real run works, at the serial slot: a device harness opens
// the subscriber page in a mobile viewport (240 to 480 CSS pixels
// wide, at least 320 tall, touch capable) with
// prefers-reduced-motion emulated to reduce, evaluates
// MOBILE_MOTION_CAPTURE_SCRIPT in the page, stamps the returned
// record with the exact head, capture time and source identity, and
// passes it here. The harness stamps captured_at in ISO form with
// an explicit zone, and a stamp after the judgement time refuses
// by name with no clock skew tolerance, because the harness clock
// is the closeout clock. The artefact returned is then fed to the
// frontend caller with the same expected head. This module itself
// runs no browser and claims no device proof; it only refuses or
// derives.
import { createHash } from 'node:crypto';

// Producer identity stamped on every artefact, so the frontend
// caller can bind the proof to this producer by name.
export const MOBILE_MOTION_PRODUCER_ID = 'mobile-motion-proof-producer';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap

const lagosDate = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

// In-page capture script for the device harness. It observes, in
// order: the real viewport, the reduced-motion media query, the
// computed animation of a probe element carrying the skeleton
// classes the stylesheet animates, and the pause control state
// before a real click, after it, and after a second click that
// restores the page. It returns observations only, no verdicts.
export const MOBILE_MOTION_CAPTURE_SCRIPT = `(() => {
  const probe = document.createElement('div');
  probe.className = 'skeleton';
  probe.innerHTML = '<i></i>';
  document.body.appendChild(probe);
  const probeStyle = getComputedStyle(probe.querySelector('i'));
  const sampled = [probeStyle.animationName];
  probe.remove(); // rule-map: D36 effect=gate
  const button = document.getElementById('motionPause');
  const state = () => button ? {
    aria_pressed: button.getAttribute('aria-pressed'),
    label: button.textContent.trim(),
    body_motion_paused: document.body.classList.contains('motion-paused'),
  } : null;
  const before = state();
  if (button) button.click();
  const after = state();
  if (button) button.click();
  const restored = state();
  return {
    viewport: {
      width: window.innerWidth,
      height: window.innerHeight,
      touch: navigator.maxTouchPoints > 0,
    },
    reduced_motion: {
      media_matches: window.matchMedia(
        '(prefers-reduced-motion: reduce)').matches,
      sampled_animation_names: sampled,
    },
    pause: { before, after, restored },
  };
})()`;

// Reduced motion is respected only when the media query matched on
// the device and every sampled animated element computed to no
// animation. An empty sample proves nothing and refuses.
function reducedMotionRespected(capture) {
  const reduced = obj(capture.reduced_motion);
  const sampled = arr(reduced.sampled_animation_names);
  return reduced.media_matches === true
    && sampled.length > 0
    && sampled.every((name) => name === 'none');
}

// The pause control is exercised only when a real click flipped the
// pressed state, the label and the body class together, and a second
// click restored all three. Partial flips refuse.
function pauseExercised(capture) {
  const pause = obj(capture.pause);
  const before = obj(pause.before);
  const after = obj(pause.after);
  const restored = obj(pause.restored);
  return before.aria_pressed === 'false'
    && before.body_motion_paused === false
    && after.aria_pressed === 'true'
    && after.body_motion_paused === true
    && nonEmpty(before.label) && nonEmpty(after.label)
    && before.label !== after.label
    && restored.aria_pressed === 'false'
    && restored.body_motion_paused === false
    && restored.label === before.label;
}

// Derive the frontend caller artefact from a capture record.
// Inputs: capture stamped by the harness with head, captured_at and
// source_id beside the observed state; options.expectedHead is the
// head the closeout expects, options.nowMs the judgement time.
// Output: { ok, reason, artefact }. On any refusal artefact is null
// and reason names the failed binding, mirroring the caller names.
export function produceMobileMotionProof(capture, options = {}) {
  const c = obj(capture);
  const nowMs = Number.isFinite(options.nowMs) ? options.nowMs : Date.now();
  const refuse = (reason) => ({ ok: false, reason, artefact: null });

  if (Object.keys(c).length === 0) {
    return refuse('mobile_proof_artefact_missing');
  }
  // A record carrying only asserted verdict booleans, with none of
  // the observed state blocks, is a claim, not a capture.
  if (!c.viewport && !c.reduced_motion && !c.pause) {
    return refuse('mobile_capture_asserted_only');
  }
  if (!nonEmpty(options.expectedHead)
    || c.head !== options.expectedHead) {
    return refuse('mobile_proof_head_mismatch');
  }
  // The stamp must be ISO with an explicit zone. Any other
  // Date.parse-able form reads with an ambiguous timezone and
  // refuses, rather than being guessed into a Lagos date.
  const isoStamp = typeof c.captured_at === 'string'
    && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/
      .test(c.captured_at);
  const capturedMs = isoStamp ? Date.parse(c.captured_at) : NaN;
  if (!Number.isFinite(capturedMs)) {
    return refuse('mobile_proof_captured_at_invalid');
  }
  // No future tolerance: the harness stamps the record on the
  // closeout clock, so a stamp after judgement time is a fabricated
  // or mis-stamped artefact, never clock skew to allow for.
  if (capturedMs > nowMs) {
    return refuse('mobile_proof_future');
  }
  if (lagosDate(capturedMs) !== lagosDate(nowMs)) {
    return refuse('mobile_proof_stale');
  }
  const viewport = obj(c.viewport);
  // A mobile claim needs a mobile shape: touch observed on the
  // device and a plausible height. A narrowed desktop window, or a
  // sliver viewport, refuses instead of proving mobile motion.
  if (!Number.isInteger(viewport.width)
    || viewport.width < 240 || viewport.width > 480
    || !Number.isInteger(viewport.height) || viewport.height < 320
    || viewport.touch !== true) {
    return refuse('mobile_proof_viewport_invalid');
  }
  if (!reducedMotionRespected(c)) {
    return refuse('mobile_capture_reduced_motion_unproven');
  }
  if (!pauseExercised(c)) {
    return refuse('mobile_capture_pause_unproven');
  }
  if (!nonEmpty(c.source_id)) {
    return refuse('mobile_proof_source_missing');
  }
  return {
    ok: true,
    reason: null,
    artefact: {
      head: c.head,
      captured_at: c.captured_at,
      viewport_width: viewport.width,
      viewport_height: viewport.height,
      viewport_touch: true,
      reduced_motion_respected: true,
      motion_pause_exercised: true,
      source_id: c.source_id,
      producer_id: MOBILE_MOTION_PRODUCER_ID,
      // Record identity and content hash derive from the capture
      // record itself, so a later edit to the artefact breaks the
      // hash the frontend caller checks for shape.
      record_id: `mobile-capture-${createHash('sha256')
        .update(JSON.stringify(c)).digest('hex').slice(0, 16)}`,
      artefact_sha256: createHash('sha256')
        .update(JSON.stringify(c)).digest('hex'),
    },
  };
}
