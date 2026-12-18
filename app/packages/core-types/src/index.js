// Shared constants. Single source of truth for tier ids and the 18+
// rule. Tier ids are ASCII slugs; display names with diacritics live
// in UI copy. Legal calls decided 17 Dec 2026 live in
// app/legal/policy.mjs: draft legal text, lawyer later, worldwide
// except blocked list, no refunds credit only, no KYC at all, Clerk
// sign-in (Google, Apple, Facebook, X, phone, username; password and
// email codes off), keep everything 2 years, any public data
// at operator risk, one tick box for all consent, beta chats logged
// under Terms accepted before pay.
export const TIERS = Object.freeze(['free-trial', 'jjc', 'obong-owo', 'odogwu']);

export const AGE_GATE = Object.freeze({
  minimumAge: 18,
  launchScope: 'worldwide_except_blocked_list',
  declaration: 'one tick box, 18 or older, before pay',
});

// Draft legal slots a lawyer fills later. Decided items are not here.
export const DRAFT_LEGAL_SLOTS = Object.freeze([
  '[DRAFT, lawyer later: advertising rules per market]',
  '[DRAFT, lawyer later: terms/privacy/refund final texts]',
  '[DRAFT, lawyer later: responsible-use wording]',
  '[DRAFT, lawyer later: stablecoin rail eligibility]',
]);
