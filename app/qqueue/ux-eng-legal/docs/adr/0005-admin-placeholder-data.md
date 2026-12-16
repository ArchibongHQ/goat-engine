# ADR 0005 Admin placeholder data
Status: accepted locally. Context: admin UI must be reviewable before hosting or real data.
Decision: local HTML and JS wired to labelled placeholder fixtures, actions mutate local state and append a local audit log.
Consequences: flows are testable now; real wiring swaps the data module only.
Revisit trigger: backend admin API is ready behind auth.
