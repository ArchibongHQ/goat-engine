# OWASP mapping (Q47)

Owner: Peter Archibong (ArchibongHQ)
Status: mapping complete as a document. It is not a pen test. The
named gaps close only on staging with a DAST run and a pen test
against the live target.

Sources of truth in code: `OWASP_MATRIX` in
`app/liveproof-q45plus/src/liveproof.mjs` (LLM Top 10, agentic rows,
ASVS chapters, each with control, test, and gap, completeness checked
by `validateOwaspMatrix`), `OWASP_MAP` in
`app/qqueue/ai-security/src/owasp.mjs`, and the chat-agent map in
`app/chat-agent/src/chat-agent.mjs`. Where they differ, the matrix
with a named gap wins.

## Coverage

- OWASP LLM Top 10 (2025), LLM01 to LLM10: all ten mapped. LLM08
  (vector and embedding weaknesses) is not applicable in beta because
  there is no vector store; revisit before any retrieval ships.
- Agentic threats: goal hijack via tool output, tool misuse and
  privilege escalation, memory and context poisoning. Tool output is
  data, never instruction. No cross-user memory. This is three rows,
  not a full agentic top 10; extend the matrix before any autonomous
  tool loop ships.
- ASVS chapters mapped: V1 architecture, V2 authentication, V3
  session, V4 access control, V5 validation and encoding, V7 error
  handling and logging, V9 communications, V10 malicious code, V13
  API, V14 configuration. Chapters not yet mapped (data protection,
  files, business logic, and the rest) must be added or marked not
  applicable with a reason before a compliance claim is made.

## Design stance

The deterministic engine selects picks; the model only explains.
That shrinks LLM04, LLM06, and LLM09 by construction. The capability
broker, safe rendering, token ceilings, confirmation cards, and the
eval gate carry most of the remaining weight.

## Open gaps, named

Live red-team on the pinned model, vendor data-processing and
retention checks, CI host with pinned actions and SBOM, browser
render proof on staging, live tool wiring, step-up MFA on the real
identity provider, branch-database row-level security proof, staging
DAST, edge and domain live, test-mode vendor webhooks, and the pen
test. Each row in the code matrix names its own gap; this page does
not close any of them.
