# Conversion adapter stance (Q63)

- Sandbox first: adapters run logged-out, in a sandbox with no
  bookmaker credential custody. Requests carrying credentials,
  password or session fields are refused before quota moves.
- No credential custody ever: the user places any bet themselves on
  the target bookmaker. A real code only comes from a live adapter
  in the gated phase, reload-verified.
- MCP stance: no MCP server is exposed for conversion, and no
  third-party MCP tool may drive a bookmaker session on a user
  behalf. Revisit only with counsel and per-bookmaker terms
  clearance recorded with a date.
- Kill switch: one switch per adapter and one global switch must
  exist before any live spike, default off, reason required to
  flip, audited. Not yet in code; that is the next proof step.
- Live spike gate: counsel opinion, terms clearance, kill switch
  proven, quota-on-attempt wording in the UI.
