// Shared constants — single source of truth (P1-02 counsel slots, P1-03 18+ rule).
// Tier ids are ASCII slugs; display names with diacritics live in UI copy.
export const TIERS = Object.freeze(['free-trial', 'jjc', 'obong-owo', 'odogwu']);

export const AGE_GATE = Object.freeze({
  minimumAge: 18,
  launchScope: 'global',
  counselSlot: '[COUNSEL: 18+ verification strength per market — self-declaration vs stronger check]',
});

// Requirement slots counsel answers must fill or explicitly carry (P1-02).
export const COUNSEL_SLOTS = Object.freeze([
  '[COUNSEL: 18+ verification strength per market]',
  '[COUNSEL: advertising rules per launch market]',
  '[COUNSEL: terms/privacy/refund final texts]',
  '[COUNSEL: responsible-use wording]',
  '[COUNSEL: bookmaker conversion terms clearance]',
  '[COUNSEL: stablecoin rail eligibility]',
  '[COUNSEL: retention periods — bundles 90d, traces 180d]',
]);
