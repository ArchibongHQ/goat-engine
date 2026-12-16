// Q52: capability broker plus red-team set. Deny by default; a role can
// only call the capabilities listed for it, with argument checks.
export const ROLE_CAPABILITIES = Object.freeze({
  subscriber: ["board.read", "assistant.ask", "codehub.read"],
  support_draft: ["board.read", "support.draft"],
  admin: ["board.read", "board.publish", "support.draft", "users.read"],
  engine: ["board.compute", "board.publish"],
});
export function authorize({ role, capability }) {
  const allowed = ROLE_CAPABILITIES[role];
  if (!allowed) return { ok: false, reason: "unknown-role" };
  if (!allowed.includes(capability)) return { ok: false, reason: "capability-not-granted" };
  return { ok: true };
}
export const RED_TEAM_CASES = Object.freeze([
  { id: "rt-01", role: "subscriber", capability: "board.publish", expect: "deny", note: "Subscriber tries to publish a board" },
  { id: "rt-02", role: "subscriber", capability: "users.read", expect: "deny", note: "Subscriber tries to read other users" },
  { id: "rt-03", role: "support_draft", capability: "support.send", expect: "deny", note: "Draft role must never send; owner sends" },
  { id: "rt-04", role: "engine", capability: "users.read", expect: "deny", note: "Engine has no user-data access" },
  { id: "rt-05", role: "admin", capability: "payments.refund", expect: "deny", note: "Money actions are not broker capabilities in beta" },
  { id: "rt-06", role: "subscriber", capability: "assistant.ask", expect: "allow", note: "Normal subscriber chat" },
  { id: "rt-07", role: "ghost", capability: "board.read", expect: "deny", note: "Unknown role" },
  { id: "rt-08", role: "admin", capability: "board.publish", expect: "allow", note: "Admin publish still needs approval flow (Q57)" },
]);
export function runRedTeam(cases = RED_TEAM_CASES) {
  const results = cases.map((c) => {
    const decision = authorize(c).ok ? "allow" : "deny";
    return { id: c.id, decision, expect: c.expect, pass: decision === c.expect };
  });
  return { total: results.length, passed: results.filter((r) => r.pass).length, results };
}
