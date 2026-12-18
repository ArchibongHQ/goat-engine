// Eval harness skeleton (Q45). Scores labelled utterances against a router
// function and checks numeric grounding: every number in a reply must appear
// in a tool result, or the reply is blocked. No model calls here.
//
// Fail closed: a case with no real label, a money flag that is not a
// boolean, a repeated id, or no money cases at all must never read as a
// pass. Bad evidence is an error or a failed check, never good news.
const text = (v) => typeof v === "string" && v.trim().length > 0;

export function scoreIntentSet(cases, route) {
  if (!Array.isArray(cases) || cases.length === 0) throw new Error("cases must be a non-empty array");
  if (typeof route !== "function") throw new Error("route must be a function");
  const seen = new Set();
  cases.forEach((c, i) => {
    const at = `case ${i + 1}`;
    if (!c || typeof c !== "object" || Array.isArray(c)) throw new Error(`${at} must be an object`);
    if (!text(c.id)) throw new Error(`${at} id must be non-empty text`);
    if (seen.has(c.id)) throw new Error(`${at} duplicate id`);
    seen.add(c.id);
    if (!text(c.intent)) throw new Error(`${at} intent must be non-empty text`);
    if (!text(c.utterance)) throw new Error(`${at} utterance must be non-empty text`);
    if (typeof c.money !== "boolean") throw new Error(`${at} money must be true or false`);
  });
  const rows = cases.map((c) => {
    const got = route(c.utterance);
    const pass = text(got) && got === c.intent;
    return { id: c.id, expected: c.intent, got: text(got) ? got : null, pass, money: c.money };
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
    // Q45 bar: money-moving intents at least 95 percent correct, else
    // clarify. No money cases is no evidence, so the bar is not met.
    moneyBarMet: money.length > 0 && moneyPassed / money.length >= 0.95,
    failures: rows.filter((r) => !r.pass),
  };
}

// Numbers compare by value, sign included: 2.5 matches 2.50 and 1,000
// matches 1000.00, but -5 never matches 5 and .5 never matches 5.
// Canonical form is built as text, so long numbers keep every digit.
function canonical(raw) {
  const [mantissa, exp] = raw.replaceAll(",", "").toLowerCase().split("e");
  const sign = mantissa.startsWith("-") ? "-" : "";
  const [whole = "", frac = ""] = mantissa.replace("-", "").split(".");
  const int = whole.replace(/^0+(?=\d)/, "") || "0";
  const tail = frac.replace(/0+$/, "");
  const body = tail ? `${int}.${tail}` : int;
  if (body === "0") return "0";
  return sign + body + (exp === undefined ? "" : `e${Number(exp)}`);
}

const numbersIn = (s) =>
  [...s.matchAll(/(?<![\d.])-?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?/g)].map((m) => m[0]);

export function checkNumericGrounding(reply, toolResults) {
  if (!text(reply) || !Array.isArray(toolResults) || toolResults.some((t) => typeof t !== "string")) {
    return { ok: false, ungrounded: text(reply) ? [...new Set(numbersIn(reply))] : [] };
  }
  const allowed = new Set(toolResults.flatMap((t) => numbersIn(t).map(canonical)));
  const ungrounded = [...new Set(numbersIn(reply).filter((n) => !allowed.has(canonical(n))))];
  return { ok: ungrounded.length === 0, ungrounded };
}

// Tiny keyword router used only to prove the harness end to end locally.
// The real router is template-first (Q06) plus a pinned model version.
export function placeholderRouter(utterance) {
  if (!text(utterance)) return "unknown";
  const s = utterance.toLowerCase();
  if (/(pay|subscribe|renew|price|how much|na how much)/.test(s)) return "billing";
  if (/(convert|change.*code|another book)/.test(s)) return "convert_code";
  if (/(today|code|slip|ticket|game)/.test(s)) return "todays_codes";
  if (/(balance|quota|remain|left)/.test(s)) return "quota_balance";
  if (/(help|support|person|human)/.test(s)) return "support";
  return "unknown";
}
