// Q50: token ceilings. Hard caps per tier, per day and per session.
// Over cap means degrade to cached or template answers, never silent spend.
export const TIER_CEILINGS = Object.freeze({
  free_trial: { dailyTokens: 2_000, sessionTokens: 800, maxOutputTokens: 300 },
  jjc: { dailyTokens: 10_000, sessionTokens: 2_000, maxOutputTokens: 500 },
  obong_owo: { dailyTokens: 60_000, sessionTokens: 6_000, maxOutputTokens: 800 },
  odogwu: { dailyTokens: 200_000, sessionTokens: 15_000, maxOutputTokens: 1_200 },
});
export const estimateTokens = (text) => Math.ceil(String(text ?? "").length / 4);
export class TokenBudget {
  constructor(tier) {
    this.ceiling = TIER_CEILINGS[tier];
    if (!this.ceiling) throw new Error(`unknown tier ${tier}`);
    this.dayUsed = 0; this.sessionUsed = 0;
  }
  check(promptText, requestedOutput = this.ceiling.maxOutputTokens) {
    const input = estimateTokens(promptText);
    const output = Math.min(requestedOutput, this.ceiling.maxOutputTokens);
    const total = input + output;
    if (this.dayUsed + total > this.ceiling.dailyTokens) return { ok: false, reason: "daily-ceiling", degrade: "template", total };
    if (this.sessionUsed + total > this.ceiling.sessionTokens) return { ok: false, reason: "session-ceiling", degrade: "template", total };
    return { ok: true, total, cappedOutput: output };
  }
  record(actualTokens) { this.dayUsed += actualTokens; this.sessionUsed += actualTokens; return this.remaining(); }
  remaining() {
    return { daily: Math.max(0, this.ceiling.dailyTokens - this.dayUsed), session: Math.max(0, this.ceiling.sessionTokens - this.sessionUsed) };
  }
  newSession() { this.sessionUsed = 0; }
}
