# Board-chat integration (local)

Wires the board product signed bundle into the chat agent injected
bundle slot. Localhost first, $0 spend, mock providers in tests.

Rules in code:

- Verify before chat: `createBoardChat` consumes the signed envelope
  through the board bundle consumer first. Tampered, expired,
  replayed, wrong-key or unknown-key bundles throw before any chat
  agent, billing check or model provider exists. A rejected bundle
  does not consume its sequence.
- Replay across restarts: pass `sequenceStorePath` (a local file) or
  `sequenceStore` (any adapter with `readLastSequence` and atomic
  `claimSequence`, the seam a Neon adapter fills later with one row
  per bundle stream; no live DB here). The file store writes
  atomically (temp file, fsync, rename) under a local lock file, so
  concurrent consumers of the same sequence have exactly one winner
  and the rest get a replay error. A corrupt store file fails
  closed: chat is not created and the file is left untouched, never
  silently reset. Verification runs before the claim, so a rejected
  bundle does not consume its sequence, and key rotation overlap
  (old and new key both in window) keeps working across restarts.
  Without a store, replay protection is in-memory only and a fresh
  process cannot see replays from before the restart.
- Picks only in the chat bundle: board selections map to chat picks
  (fixture, market, odds, claimed probability from confidence, EV
  derived as probability times odds minus 1 where the board did not
  carry one, story, rationale, coverage). Slip codes never enter the
  chat bundle or a model prompt.
- Codes from the tier read model only: today-code answers append
  slips from `tierReadModel`, the same read model Telegram parity
  uses, so chat and Telegram cannot disagree. Free Trial, unpaid and
  still-queued replies carry no codes. Feeling Lucky reaches only
  tiers whose read model carries it. Any code a tier may not see is
  scrubbed from replies, confirm cards and tool cards, including a
  code smuggled into a selection rationale or model text.
- Synthetic fixture codes stay labelled: the board carries its
  synthetic flag and code label through signing into the tier read
  model, and chat and Telegram replies append the label (synthetic,
  not bookable) wherever those codes appear. A bundle relabelled as
  real fails fingerprint verification like any other tamper.
- Honest empty and stale boards: no selections means no invented
  pick and no empty confirm card. A stale board is labelled stale.
- The raw agent and raw board are not exposed, so callers cannot
  bypass tier fencing.

Gated, not built here: live bundle feed delivery into this adapter
(owner: deploy slice), live Telegram webhook deployment (owner:
deploy slice), live Neon sequence store adapter (owner: data slice;
the local file adapter and interface are built, the async Neon
consumer variant lands with it).

Tests: `app/tests/board-chat-integration.test.mjs`, the adversarial
`app/tests/board-chat-reviewer.test.mjs` (wrong key, unsigned board,
rationale smuggling, tier spoof strings, fencing bypass),
`app/tests/board-chat-refresh.test.mjs` (synthetic code labelling,
tier fencing and tamper or replay on the current board head), and
`app/tests/board-chat-sequence-store.test.mjs` (restart replay,
corrupt store fail-closed, concurrent claim, rejected bundle,
key rotation overlap).
