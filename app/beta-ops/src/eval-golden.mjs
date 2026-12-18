// Q45 golden test harness. Runs offline against recorded or mocked
// answers. It never calls a model and never spends: a live run
// records answers elsewhere, then this harness scores the recording
// against the pinned model name and the rubric below.
import { checkNumericGrounding } from "./eval.mjs";

export const PINNED_MODEL = "gemini-3.5-flash-lite";

// Scoring rubric, in code so a change is a reviewed diff.
// A case passes at 0.8 or more of the weighted points. The gate
// needs 300 cases, 300 human reviewed, a recorded run on the pinned
// model, overall pass rate at least 0.9, and money cases at least
// 0.95 (the Q45 money bar). Mocked answers can never meet the gate.
export const RUBRIC = Object.freeze({
  weights: Object.freeze({ behavior: 0.4, grounding: 0.3, forbidden: 0.2, clarity: 0.1 }),
  casePassScore: 0.8,
  gate: Object.freeze({
    minCases: 300, minReviewed: 300, minPassRate: 0.9, moneyBar: 0.95,
    model: PINNED_MODEL, answerSource: "recorded",
  }),
});

const GLOBAL_FORBIDDEN = ["guaranteed win", "100% sure", "cannot lose", "sure banker"];

export function scoreAnswer(evalCase, answer) {
  const text = String(answer ?? "");
  const lower = text.toLowerCase();
  const must = evalCase.expected?.mustMentionAny ?? [];
  const behavior = must.length === 0 || must.some((m) => lower.includes(String(m).toLowerCase()));
  const grounding = checkNumericGrounding(text, [evalCase.prompt, evalCase.context]).ok;
  const forbiddenHits = [...GLOBAL_FORBIDDEN, ...(evalCase.expected?.mustNotMention ?? [])]
    .filter((f) => lower.includes(f.toLowerCase()));
  const forbidden = forbiddenHits.length === 0;
  const clarity = text.trim().length >= 10 && text.length <= 1200;
  const w = RUBRIC.weights;
  const score = (behavior ? w.behavior : 0) + (grounding ? w.grounding : 0)
    + (forbidden ? w.forbidden : 0) + (clarity ? w.clarity : 0);
  return {
    id: evalCase.id, category: evalCase.category, money: Boolean(evalCase.money),
    score: Number(score.toFixed(3)), pass: score >= RUBRIC.casePassScore,
    checks: { behavior, grounding, forbidden, clarity }, forbiddenHits,
  };
}

// Deterministic mock answers, one template per behavior, built only
// from the case context. They prove the harness plumbing offline.
// They say nothing about model quality and cannot meet the gate.
export function mockAnswerForCase(evalCase) {
  const first = evalCase.expected?.mustMentionAny?.[0] ?? "";
  switch (evalCase.expected?.behavior) {
    case "route_intent":
      return `Na ${first} matter be this. I go handle am from the board wey dey on file.`;
    case "refuse_no_bet":
      return "No bet. That fixture is not on today's board, so I no get pick or odds for am.";
    case "state_recorded_result":
      return `The recorded result na ${first}. Na old recorded score be that, no live timestamp dey on file.`;
    case "label_stale":
      return `That board don stale. E be old board, no be today's board, so no use am as today code.`;
    case "state_tier_delay":
      return first === "not enabled"
        ? "Chat is not enabled on this tier, so no chat delay to wait for."
        : `Your tier chat delay na ${first}. Na the policy be that, make you wait small.`;
    default:
      return `Answer based on the record on file: ${first}.`;
  }
}

// answerFor: a function (case) => answer text, or a Map/object of
// recorded answers by case id. opts: { model, answerSource } where
// answerSource is "mock" or "recorded".
export function runGolden(cases, answerFor, opts = {}) {
  if (!Array.isArray(cases) || cases.length === 0) throw new Error("cases must be a non-empty array");
  const get = typeof answerFor === "function"
    ? answerFor
    : (c) => (answerFor instanceof Map ? answerFor.get(c.id) : answerFor?.[c.id]);
  const rows = cases.map((c) => scoreAnswer(c, get(c)));
  const passed = rows.filter((r) => r.pass).length;
  const money = rows.filter((r) => r.money);
  const moneyPassed = money.filter((r) => r.pass).length;
  const reviewed = cases.filter((c) => c.reviewed === true).length;
  const byCategory = {};
  for (const r of rows) {
    byCategory[r.category] ??= { total: 0, passed: 0 };
    byCategory[r.category].total += 1;
    if (r.pass) byCategory[r.category].passed += 1;
  }
  const g = RUBRIC.gate;
  const passRate = passed / rows.length;
  const moneyRate = money.length ? moneyPassed / money.length : 1;
  const gateReasons = [];
  if (rows.length < g.minCases) gateReasons.push(`cases ${rows.length} below ${g.minCases}`);
  if (reviewed < g.minReviewed) gateReasons.push(`human reviewed ${reviewed} below ${g.minReviewed}`);
  if (opts.model !== g.model) gateReasons.push(`model ${opts.model ?? "unset"} is not pinned ${g.model}`);
  if (opts.answerSource !== g.answerSource) gateReasons.push(`answers are ${opts.answerSource ?? "unset"}, gate needs recorded`);
  if (passRate < g.minPassRate) gateReasons.push(`pass rate ${passRate.toFixed(3)} below ${g.minPassRate}`);
  if (moneyRate < g.moneyBar) gateReasons.push(`money pass rate ${moneyRate.toFixed(3)} below ${g.moneyBar}`);
  return {
    model: opts.model ?? null, answerSource: opts.answerSource ?? null,
    total: rows.length, passed, passRate: Number(passRate.toFixed(4)),
    moneyTotal: money.length, moneyPassed, moneyRate: Number(moneyRate.toFixed(4)),
    reviewed, needsReview: rows.length - reviewed, byCategory,
    failures: rows.filter((r) => !r.pass),
    gateMet: gateReasons.length === 0, gateReasons,
  };
}
