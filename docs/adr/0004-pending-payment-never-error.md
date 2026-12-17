# ADR 0004 Pending payment
Status: accepted locally. Context: provider webhooks arrive late.
Decision: pending state with reference ID, late webhook confirms, never an error screen.
Consequences: fewer double payments and support panics.
Revisit trigger: provider adds synchronous confirmation guarantees.
