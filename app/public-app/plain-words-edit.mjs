// PROD-015: plain words slip edit and verified rebook.
// Supported instructions: "remove <part of the match name>" and
// "change <part of the match name> to <new outcome>". An instruction
// that matches no leg, or more than one leg, is refused with the
// candidates named. The edited slip is rebooked only through an
// injected booker, and the new code is presented as loadable only
// after an injected verifier confirms the booked legs match the
// edited legs by market name, specifier, and outcome. Without a
// booker or verifier the answer says so and returns no code.
import { legIdentity, validateResolvedLegs }
  from './live-code-resolution.mjs';

function findLeg(legs, fragment) {
  const needle = fragment.trim().toLowerCase();
  const hits = legs
    .map((leg, index) => ({ leg, index }))
    .filter(({ leg }) => String(leg.match ?? '')
      .toLowerCase().includes(needle));
  return hits;
}

export function applyPlainWordsEdit(legs, instruction) {
  const text = String(instruction ?? '').trim();
  const problems = validateResolvedLegs(legs);
  if (problems.length) {
    return { status: 'refused', legs: null, changes: [],
      reason: `The slip cannot be edited: ${problems.join('; ')}.` };
  }
  const remove = text.match(/^(?:remove|drop|delete)\s+(.+)$/i);
  const change = text.match(/^change\s+(.+?)\s+to\s+(.+)$/i);
  if (!remove && !change) {
    return { status: 'refused', legs: null, changes: [],
      reason: 'That instruction is not understood. Say "remove" '
        + 'plus part of the match name, or "change" plus part of '
        + 'the match name plus "to" plus the new outcome.' };
  }
  const fragment = (remove || change)[1];
  const hits = findLeg(legs, fragment);
  if (hits.length === 0) {
    return { status: 'refused', legs: null, changes: [],
      reason: `No leg matches "${fragment}", so nothing was changed.` };
  }
  if (hits.length > 1) {
    return { status: 'refused', legs: null, changes: [],
      reason: `"${fragment}" matches more than one leg `
        + `(${hits.map((h) => h.leg.match).join('; ')}), so say `
        + 'more of the match name and nothing was changed.' };
  }
  const { leg, index } = hits[0];
  if (remove) {
    if (legs.length === 1) {
      return { status: 'refused', legs: null, changes: [],
        reason: 'Removing the only leg would leave an empty slip, '
          + 'so nothing was changed.' };
    }
    return { status: 'edited',
      legs: legs.filter((_, i) => i !== index),
      changes: [`Removed ${leg.match} (${leg.market}: ${leg.outcome}).`],
      reason: 'The edit is listed in changes and needs a verified '
        + 'rebook before any new code is shown.' };
  }
  const outcome = change[2].trim();
  if (!outcome || outcome.toLowerCase() === String(leg.outcome).toLowerCase()) {
    return { status: 'refused', legs: null, changes: [],
      reason: `The new outcome must differ from the current `
        + `outcome "${leg.outcome}", so nothing was changed.` };
  }
  const edited = legs.map((row, i) => (i === index
    ? { ...row, outcome, odds: null } : row));
  return { status: 'edited', legs: edited,
    changes: [`Changed ${leg.match} (${leg.market}) from `
      + `"${leg.outcome}" to "${outcome}". Odds for this leg must `
      + 'come from the rebook, not the old slip.'],
    reason: 'The edit is listed in changes and needs a verified '
      + 'rebook before any new code is shown.' };
}

export async function rebookEditedSlip({ legs, booker, verifier } = {}) {
  if (!Array.isArray(legs) || legs.length === 0) {
    return { status: 'refused', code: null, verified: false,
      reason: 'There are no edited legs to rebook.' };
  }
  if (typeof booker !== 'function' || typeof verifier !== 'function') {
    return { status: 'unavailable', code: null, verified: false,
      reason: 'Verified rebooking is not wired yet, so no new code '
        + 'is shown. An unverified code could load different games '
        + 'from the ones you edited.' };
  }
  let booked;
  try {
    booked = await booker(legs);
  } catch {
    return { status: 'unavailable', code: null, verified: false,
      reason: 'The bookmaker could not be reached to rebook the '
        + 'edited slip, so no code is shown.' };
  }
  const code = String(booked?.code ?? '').trim();
  if (!code) {
    return { status: 'refused', code: null, verified: false,
      reason: 'The rebook returned no code, so nothing is shown.' };
  }
  let bookedLegs;
  try {
    bookedLegs = await verifier(code);
  } catch {
    return { status: 'refused', code: null, verified: false,
      reason: 'The new code could not be loaded back for checking, '
        + 'so it is not presented as loadable.' };
  }
  const wanted = legs.map(legIdentity).sort();
  const got = (Array.isArray(bookedLegs) ? bookedLegs : [])
    .map(legIdentity).sort();
  if (wanted.some((id) => !id)
      || JSON.stringify(wanted) !== JSON.stringify(got)) {
    return { status: 'refused', code: null, verified: false,
      reason: 'The loaded code does not match the edited legs by '
        + 'market name, specifier, and outcome, so it is withheld.' };
  }
  return { status: 'verified', code, verified: true,
    reason: 'The new code was loaded back and every leg matches '
      + 'the edited slip.' };
}
