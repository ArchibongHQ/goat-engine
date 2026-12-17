# AI disclosure and model card (Q51)

Owner: Peter Archibong (ArchibongHQ)
Status: ready to publish on the public site. Provider names confirm
at account setup; do not publish a provider name that is not under a
signed account.

## Disclosure shown to users

You are chatting with an AI assistant. Picks come from a deterministic
analysis engine; the assistant explains them. Nothing here is a
guarantee of winning. 18+ only. Bet only money you can afford to lose.

Pidgin: Na AI assistant you dey talk to. The picks na from analysis
engine; the assistant just dey explain am. Nothing here na guarantee
say you go win.

## Model card

- Name: GOAT AI assistant (interface layer)
- Role: explains deterministic engine output, reshapes slips on
  request, and answers account questions from templates. It never
  selects picks, computes probability, or sets odds itself.
- Primary provider: Gemini free tier (Nigeria), gated on account setup.
- Fallback provider: DeepSeek, gated on account setup. No personal
  data is sent to the fallback; text is stripped first and the route
  is logged.
- Inputs: the user question, the daily board pick, and its rationale.
- Outputs: plain-language explanation. Pidgin is supported.
- Limitations: the assistant can misstate a number, so the rationale
  under each pick is the source of truth. There are no live odds in
  chat. Confidence is judgement until about 30 scored days allow
  fitted calibration. Screenshot import needs user confirmation of
  every low-confidence leg.
- Evaluation gate: the Pidgin and safety eval set must pass before a
  prompt or model change ships. Seed cases are not human-reviewed
  until marked reviewed; the gate refuses to call an unreviewed set
  live-ready.
- Data: conversation export and delete live in settings. Export
  carries the disclosure text. Deletion removes the stored
  conversation; vendor-side deletion follows the privacy policy.
- Claims: no profit or guaranteed-win language, per
  `docs/claims-policy.md`.
- Version: 0.1.0-beta-local. Bump on every provider, prompt, or
  role change, and keep the prior version in git history.
