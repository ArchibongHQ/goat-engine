# OWASP map (Q47)

Source of truth in code: `src/owasp.mjs` (`OWASP_MAP`, `owaspCoverage()`),
so this page cannot drift silently from the tested data. It covers the
OWASP LLM Top 10 (2025) LLM01 to LLM10 plus the web risks that apply:
broken access control, cryptographic failures, injection, security
misconfiguration, authentication failures and logging failures.

Design stance: the deterministic engine selects picks; the LLM only
explains. That single choice shrinks LLM04, LLM06 and LLM09. The broker
(Q52), safe rendering (Q46), token ceilings (Q50) and eval gate (Q45)
carry most of the remaining weight. LLM08 is not applicable in beta
because there is no vector store; revisit before any retrieval ships.
