# Data protection impact assessment, draft (Q111)

Owner: Peter Archibong (ArchibongHQ)
Status: DRAFT, 17 Dec 2026. No lawyer opinion exists yet. Counsel
verifies every line before live money or live personal data at scale.
Entity name, registration number and privacy contact are bracketed
until incorporation and counsel settle them.

Operating entity: [OPERATING ENTITY LEGAL NAME - to be completed from the verified CAC record before live money; no entity name is claimed in this draft].

Scope: the assistant, profiling by tier and usage, slip conversion,
beta chat logging, and cross-border model providers.

## What could go wrong, and what we do

- Chat text reaches a model provider. Free-tier inputs may be used for
  training by one provider, and the fallback stores data in China.
  Controls: geo-fence where the Terms require it, training opt-out
  where offered, no personal data to the fallback, a plain warning
  never to send secrets or payment details to the assistant.
- A support message carries card details or a password by mistake.
  Controls: macros tell users never to send them, drafts are human
  reviewed before sending, nothing auto-sends.
- Self-exclusion is reversed early under pressure. Control: support
  cannot reverse an exclusion early, by anyone, and the state is
  enforced in code, not by policy alone.
- Conversion inputs reveal betting habits. Controls: no bookmaker
  credentials are ever collected, users load their own codes, codes
  are kept 2 years then deleted or anonymised.
- Profiling by tier and quota feels like surveillance. Controls: quota
  meters are shown to the user, analytics is consent gated, personal
  data is never sold.
- A vendor breach exposes account data. Controls: secrets server side
  only, admin locked and logged, breach plan and 72-hour duty wording
  for counsel.

## Residual risk and decision

Residual risk is medium until counsel verifies provider terms, regions
and transfer safeguards, and until live vendor contracts exist. Draft
decision: proceed to beta only with the controls above live, and
re-run this assessment when a provider, region or purpose changes.
