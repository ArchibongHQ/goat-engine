# ADR 0006: Edge workers deferred, single host first

Status: accepted locally, deploy gated. 17 Dec 2026 (WAT).
Context: the beta audience is Nigeria plus diaspora. A single host
with a tunnel is simpler to run solo and costs nothing until launch
gates pass. Edge workers add a second runtime, a second deploy path
and vendor-specific APIs before any measured latency problem exists.
Decision: launch on one host (Coolify or Dokploy class deploy layer).
No edge worker runtime in the request path for beta.
Consequences: chat latency for far regions rides on one region.
Operations stay one host, one backup story, one rollback. Portability
is kept by plain HTTP services and portable SQL only.
Revisit trigger: p95 chat latency over 3 seconds from a non-African
region, measured two weeks running. Guessed latency does not reopen
this record.
