// Q51: AI disclosure and model card. Shown to users; completeness is
// validated so a release cannot ship with silent gaps.
export const AI_DISCLOSURE = Object.freeze({
  short: "You are chatting with an AI assistant. Picks come from a deterministic analysis engine; the assistant explains them. Nothing here is a guarantee of winning.",
  pidgin: "Na AI assistant you dey talk to. The picks na from analysis engine; the assistant just dey explain am. Nothing here na guarantee say you go win.",
  points: [
    "The assistant can be wrong; check the rationale under each pick",
    "Confidence is judgement until enough scored days allow fitted calibration",
    "No personal data is sent to the fallback AI provider",
    "Bet only money you can afford to lose; 18+ only",
  ],
});
export const MODEL_CARD = Object.freeze({
  name: "GOAT AI assistant (interface layer)",
  role: "Explains deterministic engine output; never selects picks itself",
  primaryProvider: "Gemini free tier (Nigeria), gated on account setup",
  fallbackProvider: "DeepSeek, no personal data sent, gated on account setup",
  inputs: "User question, board pick and rationale text",
  outputs: "Plain-language explanation, Pidgin supported",
  limitations: ["Can misstate numbers; rationale text is the source of truth", "No live odds inside chat", "Confidence uncalibrated until about 30 scored days"],
  evalGate: "Pidgin and safety eval set must pass at 90 percent before prompt changes ship",
  dataRetention: "Chat logs retained per privacy policy; deletion on request",
  owner: "Peter Archibong (ArchibongHQ)",
  version: "0.1.0-beta-local",
});
export function validateModelCard(card = MODEL_CARD) {
  const required = ["name", "role", "primaryProvider", "fallbackProvider", "inputs", "outputs", "limitations", "evalGate", "dataRetention", "owner", "version"];
  const missing = required.filter((k) => !card[k] || (Array.isArray(card[k]) && card[k].length === 0));
  return { ok: missing.length === 0, missing };
}
