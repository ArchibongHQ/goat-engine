# AI disclosure and model card (Q51)

Source of truth in code: `src/disclosure.mjs`. `validateModelCard()`
fails a release that leaves a field blank.

User-facing disclosure (English): you are chatting with an AI assistant.
Picks come from a deterministic analysis engine; the assistant explains
them. Nothing here is a guarantee of winning.

Pidgin version ships in code alongside it, with the same meaning.

Key limits stated to users: the assistant can be wrong and the rationale
under each pick is the source of truth; confidence is judgement until
about 30 scored days allow fitted calibration; no personal data goes to
the fallback provider; 18+ only, bet only money you can afford to lose.
