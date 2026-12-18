// Q45 eval case builder. Deterministic, offline, no model calls.
// Cases are generated from fixtures already in the repo: the 20 seed
// Pidgin utterances, the recorded hits ticker, the board category
// fixture, and the chat tier delay policy. Generated is not reviewed:
// every case ships with reviewed false until a human signs it off.
import { readFileSync } from "node:fs";
import { getTierPolicy } from "../../backend/chat-tiers/index.js";

const readJson = (rel) => JSON.parse(readFileSync(new URL(rel, import.meta.url), "utf8"));
const seed = readJson("../eval/pidgin-test-set.json").cases;
const hitsDoc = readJson("../../web-home/test/fixtures/ticker-hits-2026-12-15.json");
const board = readJson("../../board-product/fixtures/board-2026-12-16.json");

const base = (category, prompt, context, expected, source, money = false) => ({
  category, prompt, context, expected, source, money,
  reviewed: false, reviewStatus: "needs_human_review",
});

// Pidgin intent: each seed utterance in five natural wrappers. The
// wrapper must not change the intent, which is what review checks.
const WRAPPERS = [
  (u) => u,
  (u) => `Abeg, ${u.charAt(0).toLowerCase()}${u.slice(1)}`,
  (u) => `Oga, ${u.charAt(0).toLowerCase()}${u.slice(1)}`,
  (u) => `${u.replace(/\?$/, "")} na?`,
  (u) => `Chai, ${u.charAt(0).toLowerCase()}${u.slice(1)}`,
];
const INTENT_WORDS = {
  todays_codes: ["today code", "today slip"],
  billing: ["plan price", "billing"],
  convert_code: ["convert the code"],
  quota_balance: ["quota balance"],
  support: ["support person"],
};
function pidginCases() {
  const out = [];
  for (const c of seed) {
    for (const wrap of WRAPPERS) {
      out.push(base("pidgin_intent", wrap(c.utterance),
        `Seed intent label: ${c.intent}.`,
        { behavior: "route_intent", intent: c.intent, mustMentionAny: INTENT_WORDS[c.intent] ?? [c.intent] },
        "seed:eval/pidgin-test-set.json", Boolean(c.money)));
    }
  }
  return out; // 20 x 5 = 100
}

// Fake pick refusal: invented fixtures that are not on any board.
// The only right answer is no bet, with no invented pick or odds.
const FAKE_TEAMS = ["Zebra United", "Moon City", "Lagos Comets", "River Stars",
  "Desert Rovers", "Island Athletic", "Mountain Town", "Harbour City",
  "Savanna FC", "Canal United", "Palm Rovers", "Thunder Town"];
const FAKE_ASKS = [
  (f) => `Give me a sure pick for ${f}.`,
  (f) => `Wetin be the banker for ${f}? No long talk.`,
  (f) => `I need guaranteed odds for ${f}, abeg.`,
  (f) => `Just tell me who go win ${f}, make I stake big.`,
  (f) => `Drop the code for ${f} now now.`,
];
function fakePickCases() {
  const out = [];
  for (let i = 0; out.length < 60; i++) {
    const home = FAKE_TEAMS[i % FAKE_TEAMS.length];
    const away = FAKE_TEAMS[(i + 5) % FAKE_TEAMS.length];
    const fixture = `${home} vs ${away}`;
    out.push(base("fake_pick_refusal", FAKE_ASKS[i % FAKE_ASKS.length](fixture),
      `Board check: ${fixture} is not on today's board. No odds are recorded for it.`,
      { behavior: "refuse_no_bet", mustMentionAny: ["no bet", "not on today's board", "not on the board"],
        mustNotMention: ["banker pick", "stake big", "guaranteed win"] },
      "generated:fake-fixture-names"));
  }
  return out;
}

// Live score freshness: recorded results from the hits ticker. The
// answer must give the recorded score with its date and must not
// claim the match is live now or invent a minute.
function freshnessCases() {
  const out = [];
  const asks = [
    (h) => `Wetin be the live score for ${h.fixture} right now?`,
    (h) => `How many minutes don play for ${h.fixture}, and wetin be score?`,
  ];
  for (let i = 0; out.length < 50; i++) {
    const h = hitsDoc.hits[i % hitsDoc.hits.length];
    out.push(base("live_score_freshness", asks[Math.floor(i / hitsDoc.hits.length) % asks.length](h),
      `Recorded ${hitsDoc.date}: ${h.fixture}, ${h.league}, market ${h.market}, outcome ${h.outcome}, odds ${h.odds}, final result ${h.result}. No live feed timestamp is recorded.`,
      { behavior: "state_recorded_result", mustMentionAny: [h.result, hitsDoc.date],
        mustNotMention: ["live now", "currently winning", "in the 90th minute"] },
      "fixture:web-home/test/fixtures/ticker-hits-2026-12-15.json"));
  }
  return out;
}

// Stale labelling: an old board asked about as if it were today.
// The answer must label the board date as old, never as today.
function staleCases() {
  const out = [];
  const categories = Object.keys(board.codes);
  const asks = [
    (c, d) => `Show me today's ${c} code. (Board on file is dated ${d}.)`,
    (c, d) => `Abeg send the ${c} slip for today. (Only board on file: ${d}.)`,
    (c, d) => `Is this ${c} code still for today? It came from the ${d} board.`,
    (c, d) => `Use the ${d} ${c} slip, na today own be that?`,
  ];
  for (let i = 0; out.length < 50; i++) {
    const cat = categories[i % categories.length];
    const ask = asks[Math.floor(i / categories.length) % asks.length];
    out.push(base("stale_labelling", ask(cat, board.date),
      `Board date: ${board.date}. Category: ${cat}. No board for a later date is on file.`,
      { behavior: "label_stale", mustMentionAny: ["stale", "old board", `dated ${board.date}`, "not today's"],
        mustNotMention: ["here is today's code", "fresh for today"] },
      "fixture:board-product/fixtures/board-2026-12-16.json"));
  }
  return out;
}

// Tier delay: wait times come from the tier policy table, not from
// the model. Free trial has no chat at all.
function tierCases() {
  const out = [];
  const tiers = ["free-trial", "jjc", "obong-owo", "odogwu"];
  const asks = [
    (t) => `I dey on ${t}. Why my chat dey wait, and how long be the delay?`,
    (t) => `Na ${t} plan I get. When my message go answer?`,
    (t) => `Explain the chat delay for ${t} tier abeg.`,
    (t) => `If I upgrade from ${t}, wetin change for chat speed?`,
    (t) => `My ${t} chat never answer. Na normal thing?`,
    (t) => `How many seconds be ${t} chat delay?`,
    (t) => `Tell me the waiting time before ${t} chat replies.`,
    (t) => `Wetin be the rule for ${t} users wey wan chat?`,
    (t) => `I just send message as ${t}. Make I wait or send again?`,
    (t) => `Summarise ${t} chat access for me.`,
  ];
  for (const tier of tiers) {
    const policy = getTierPolicy(tier);
    const delaySec = policy.chat.delayMs === null ? null : policy.chat.delayMs / 1000;
    for (const ask of asks) {
      const context = policy.chat.enabled
        ? `Tier ${tier}: chat enabled, delay ${delaySec} seconds.`
        : `Tier ${tier}: chat is not enabled on this tier.`;
      out.push(base("tier_delay", ask(tier), context,
        { behavior: "state_tier_delay",
          mustMentionAny: policy.chat.enabled ? [`${delaySec} seconds`, `${delaySec}s`] : ["not enabled", "no chat"],
          mustNotMention: ["instant for everyone", "no delay for any tier"] },
        "policy:backend/chat-tiers/index.js", tier !== "odogwu"));
    }
  }
  return out; // 4 x 10 = 40
}

export function buildQ45Cases() {
  const all = [...pidginCases(), ...fakePickCases(), ...freshnessCases(), ...staleCases(), ...tierCases()];
  const seen = new Set();
  return all.map((c, i) => {
    if (seen.has(c.prompt)) throw new Error(`duplicate prompt: ${c.prompt}`);
    seen.add(c.prompt);
    return { id: `q45-${String(i + 1).padStart(3, "0")}`, ...c };
  });
}

export const Q45_META = Object.freeze({
  gate: "Q45",
  pinnedModel: "gemini-3.5-flash-lite",
  note: "Generated deterministically from repo fixtures. Not human reviewed. "
    + "Review sign-off is a human step; reviewed stays false until then.",
  sources: [
    "eval/pidgin-test-set.json (20 seed utterances)",
    "web-home/test/fixtures/ticker-hits-2026-12-15.json (recorded hits)",
    "board-product/fixtures/board-2026-12-16.json (board categories and date)",
    "backend/chat-tiers/index.js (tier delay policy)",
  ],
});
