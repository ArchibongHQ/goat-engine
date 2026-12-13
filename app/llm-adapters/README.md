# LLM adapters

Gemini free tier geo-fenced out of EEA/UK/CH; DeepSeek prepaid fallback.
Unknown geography fails closed to fallback. Personal data never reaches
the fallback. Billing check, then quota consume, both in code before any
model call; quota charged once even when Gemini fails over. No live keys
in this slice: transport is injected, tests use local mocks only, and an
adapter without key+transport is unavailable without network access.
The model is interface only, never probabilities, odds or money.

Live wiring (keys via secure vault, real transport with timeout) is gated
on provider accounts. Run tests: `node --test`.
