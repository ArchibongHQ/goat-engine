# Incident pack (Q62)

Source of truth in code: `src/incident.mjs`.

Severities sev1 to sev4 carry response and update windows. Sev1 includes
a wrong board reaching subscribers, full outage, data exposure or a key
leak. The first-hour runbook starts with stopping the harm: withhold the
board, revoke the key, disable the feature. Evidence is preserved with
WAT timestamps. User updates use the comms template, which always states
the next update window and that times are Nigerian time. Every incident
closes with a blameless postmortem naming the system gap, fixes with
owners and dates. Alert channel wiring is gated on hosting.
