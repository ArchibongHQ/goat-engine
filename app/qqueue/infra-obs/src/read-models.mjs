// Q69 per-tier read models. The board is written once; each tier reads a
// view fenced by its release delay. Delay is enforced at read time from
// publishedAt, so a leaked early view cannot be produced by this layer.
// Tier delays match the decided subscriber tiers (15 Dec 2026).

// Free Trial is one coded 3 odds opportunity in total.
// Days with no code before your first coded day do not use it up.
// Your first coded day is your only chance to reveal it.
// It expires at the end of that Lagos board date.
// If you miss that day, there is no second chance.
export const TIERS = {
  free_trial: { delaySeconds: null, chat: false, label: "Free Trial (one coded 3 odds opportunity in total, no chat)" },
  jjc: { delaySeconds: 60, chat: true, label: "JJC" },
  obong_owo: { delaySeconds: 10, chat: true, label: "Obong Owo" },
  odogwu: { delaySeconds: 0, chat: true, label: "Odogwu" },
};

// board: { id, publishedAt (ISO), picks: [...] }
// Returns { visible, releaseAt, picks } with picks empty until release.
export function tierView(board, tierId, nowIso) {
  const tier = TIERS[tierId];
  if (!tier) throw new Error(`unknown tier ${tierId}`);
  if (!board?.publishedAt) throw new Error("board.publishedAt required");
  if (tier.delaySeconds === null) {
    // Free trial sees no board picks in this model; trial scope is set by
    // the product slice, and defaulting closed is the safe placeholder.
    return { tier: tierId, visible: false, releaseAt: null, picks: [], reason: "trial-no-board" };
  }
  const releaseAtMs = Date.parse(board.publishedAt) + tier.delaySeconds * 1000;
  const visible = Date.parse(nowIso) >= releaseAtMs;
  return {
    tier: tierId,
    visible,
    releaseAt: new Date(releaseAtMs).toISOString(),
    picks: visible ? board.picks : [],
    reason: visible ? "released" : "delay-not-elapsed",
  };
}

// Materialised read model rows: one row per tier per board, rebuilt on
// publish. Keeps reads cheap and makes the fence auditable in one table.
export function buildReadModelRows(board) {
  return Object.keys(TIERS).map((tierId) => {
    const tier = TIERS[tierId];
    return {
      boardId: board.id,
      tier: tierId,
      releaseAt: tier.delaySeconds === null
        ? null
        : new Date(Date.parse(board.publishedAt) + tier.delaySeconds * 1000).toISOString(),
      pickCount: tier.delaySeconds === null ? 0 : board.picks.length,
    };
  });
}
