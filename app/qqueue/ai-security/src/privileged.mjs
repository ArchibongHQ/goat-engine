// Q54: privileged actions. Registry plus policy: step-up auth always,
// dual control for the irreversible ones, confirmation token (Q48) bound
// to the exact payload before execution.
export const PRIVILEGED_ACTIONS = Object.freeze({
  "board.publish": { stepUp: true, dualControl: false, confirm: true, reversible: true },
  "board.withhold": { stepUp: true, dualControl: false, confirm: true, reversible: true },
  "users.export": { stepUp: true, dualControl: true, confirm: true, reversible: false },
  "users.delete": { stepUp: true, dualControl: true, confirm: true, reversible: false },
  "keys.rotate": { stepUp: true, dualControl: true, confirm: true, reversible: false },
  "payments.refund": { stepUp: true, dualControl: true, confirm: true, reversible: false, gated: "money phase, counsel and provider gates" },
  "support.send": { stepUp: false, dualControl: false, confirm: true, reversible: false, note: "Assistant drafts, owner sends" },
});
export function evaluatePrivileged(action, { stepUpDone = false, approvers = [], actor, confirmationOk = false } = {}) {
  const policy = PRIVILEGED_ACTIONS[action];
  if (!policy) return { ok: false, reason: "unknown-action" };
  if (policy.gated) return { ok: false, reason: "gated", detail: policy.gated };
  if (policy.stepUp && !stepUpDone) return { ok: false, reason: "step-up-required" };
  if (policy.confirm && !confirmationOk) return { ok: false, reason: "confirmation-required" };
  if (policy.dualControl) {
    const others = [...new Set(approvers)].filter((a) => a !== actor);
    if (others.length < 1) return { ok: false, reason: "dual-control-required" };
  }
  return { ok: true };
}
