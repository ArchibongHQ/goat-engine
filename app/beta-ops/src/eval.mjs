// Eval harness skeleton (Q45). Scores labelled utterances against a router
// function and checks numeric grounding: every number in a reply must appear
// in a tool result, or the reply is blocked. No model calls here.
export function scoreIntentSet(cases, route) {
  if (!Array.isArray(cases) || cases.length === 0) throw new Error("cases must be a non-empty array");
  const rows = cases.map((c) => {
    const got = route(c.utterance);
    return { id: c.id, expected: c.intent, got, pass: got === c.intent, money: Boolean(c.money) };
  });
  const passed = rows.filter((r) => r.pass).length;
  const money = rows.filter((r) => r.money);
  const moneyPassed = money.filter((r) => r.pass).length;
  return {
    total: rows.length,
    passed,
    accuracy: passed / rows.length,
    moneyTotal: money.length,
    moneyAccuracy: money.length ? moneyPassed / money.length : null,
    // Q45 bar: money-moving intents at least 95 percent correct, else clarify.
    moneyBarMet: money.length === 0 || moneyPassed / money.length >= 0.95,
    failures: rows.filter((r) => !r.pass),
  };
}

export function checkNumericGrounding(reply, toolResults) {
  const allowed = new Set();
  for (const t of toolResults) {
    for (const m of String(t).match(/\d+(?:\.\d+)?/g) ?? []) allowed.add(m);
  }
  const inReply = String(reply).match(/\d+(?:\.\d+)?/g) ?? [];
  const ungrounded = [...new Set(inReply.filter((n) => !allowed.has(n)))];
  return { ok: ungrounded.length === 0, ungrounded };
}

// Tiny keyword router used only to prove the harness end to end locally.
// The real router is template-first (Q06) plus a pinned model version.
export function placeholderRouter(utterance) {
  const s = String(utterance).toLowerCase();
  if (/(pay|subscribe|renew|price|how much|na how much)/.test(s)) return "billing";
  if (/(convert|change.*code|another book)/.test(s)) return "convert_code";
  if (/(today|code|slip|ticket|game)/.test(s)) return "todays_codes";
  if (/(balance|quota|remain|left)/.test(s)) return "quota_balance";
  if (/(help|support|person|human)/.test(s)) return "support";
  return "unknown";
}
