// Q69 per-tier read models. The board is written once; each tier reads a
// view fenced by its release delay. Delay is enforced at read time from
// publishedAt, so a leaked early view cannot be produced by this layer.
// Tier delays match the decided subscriber tiers (15 Dec 2026).

// The delay table is the fence, so it is frozen: no caller may edit a
// delay at runtime and release a lower tier early.
export const TIERS = Object.freeze({
  free_trial: Object.freeze({ delaySeconds: null, chat: false, label: "Free Trial (1 day, no chat)" }),
  jjc: Object.freeze({ delaySeconds: 60, chat: true, label: "JJC" }),
  obong_owo: Object.freeze({ delaySeconds: 10, chat: true, label: "Obong Owo" }),
  odogwu: Object.freeze({ delaySeconds: 0, chat: true, label: "Odogwu" }),
});

// Bad inputs fail closed with a named error. An unreadable publish
// time used to crash on toISOString, a missing picks list released a
// view with no picks field, and inherited names such as "__proto__"
// were read as tiers.
function checkedBoard(board, { needId = false } = {}) {
  if (needId && (typeof board?.id !== "string" || !board.id.trim())) {
    throw new Error("board.id required");
  }
  const publishedAtMs = Date.parse(board?.publishedAt);
  if (!Number.isFinite(publishedAtMs)) {
    throw new Error("board.publishedAt must be a valid time");
  }
  if (!Array.isArray(board?.picks)) {
    throw new Error("board.picks must be a list");
  }
  return publishedAtMs;
}

// board: { id, publishedAt (ISO), picks: [...] }
// Returns { visible, releaseAt, picks } with picks empty until release.
export function tierView(board, tierId, nowIso) {
  if (!Object.hasOwn(TIERS, tierId)) throw new Error(`unknown tier ${tierId}`);
  const tier = TIERS[tierId];
  const publishedAtMs = checkedBoard(board);
  const nowMs = Date.parse(nowIso);
  if (!Number.isFinite(nowMs)) throw new Error("now must be a valid time");
  if (tier.delaySeconds === null) {
    // Free trial sees no board picks in this model; trial scope is set by
    // the product slice, and defaulting closed is the safe placeholder.
    return { tier: tierId, visible: false, releaseAt: null, picks: [], reason: "trial-no-board" };
  }
  const releaseAtMs = publishedAtMs + tier.delaySeconds * 1000;
  const visible = nowMs >= releaseAtMs;
  return {
    tier: tierId,
    visible,
    releaseAt: new Date(releaseAtMs).toISOString(),
    // A copy, so editing a released view cannot edit the board.
    picks: visible ? [...board.picks] : [],
    reason: visible ? "released" : "delay-not-elapsed",
  };
}

// Materialised read model rows: one row per tier per board, rebuilt on
// publish. Keeps reads cheap and makes the fence auditable in one table.
export function buildReadModelRows(board) {
  const publishedAtMs = checkedBoard(board, { needId: true });
  return Object.keys(TIERS).map((tierId) => {
    const tier = TIERS[tierId];
    return {
      boardId: board.id,
      tier: tierId,
      releaseAt: tier.delaySeconds === null
        ? null
        : new Date(publishedAtMs + tier.delaySeconds * 1000).toISOString(),
      pickCount: tier.delaySeconds === null ? 0 : board.picks.length,
    };
  });
}
