import { test } from "node:test";
import assert from "node:assert/strict";
import { TUNNEL_DECISION, validateTunnelDecision, betaBlockers } from "../src/spec.mjs";

const approved = {
  ...TUNNEL_DECISION,
  status: "approved",
  publicHostname: "admin.example.com",
};

test("Q66 tunnel decision is frozen, so a caller cannot approve it in place", () => {
  assert.equal(Object.isFrozen(TUNNEL_DECISION), true);
  assert.equal(Object.isFrozen(TUNNEL_DECISION.rejected), true);
  assert.throws(() => { TUNNEL_DECISION.status = "approved"; }, TypeError);
  assert.match(betaBlockers().join("\n"), /Q66 tunnel decision not approved/);
});

test("Q66 validator refuses unknown status, open ports, a repo token and bad hostnames", () => {
  const base = validateTunnelDecision();
  assert.equal(base.ok, true);
  assert.deepEqual(base.placeholders, ["tunnelToken", "publicHostname"]);

  for (const bad of [null, "approved", 42]) {
    assert.equal(validateTunnelDecision(bad).ok, false);
  }
  assert.equal(validateTunnelDecision({ ...approved, status: "yes" }).ok, false);
  assert.equal(validateTunnelDecision({ ...approved, choice: "open inbound ports" }).ok, false);

  const secret = "not-a-real-token-value";
  const withToken = validateTunnelDecision({ ...approved, tunnelToken: secret });
  assert.equal(withToken.ok, false);
  assert.equal(withToken.errors.join("\n").includes(secret), false);

  for (const host of ["https://admin.example.com", "admin.example.com/path", "localhost", "admin.local", ""]) {
    assert.equal(validateTunnelDecision({ ...approved, publicHostname: host }).ok, false, host);
  }
  assert.equal(validateTunnelDecision(approved).ok, true);
});

test("Q66 beta blockers name the hostname placeholder and invalid decisions", () => {
  assert.match(betaBlockers().join("\n"), /Q66 tunnel public hostname not set/);

  const q66 = betaBlockers(approved).filter((b) => b.startsWith("Q66"));
  assert.deepEqual(q66, ["Q66 tunnel token not in Secure Vault (secret)"]);

  const invalid = betaBlockers({ ...approved, choice: "open inbound ports" }).join("\n");
  assert.match(invalid, /Q66 tunnel decision invalid/);
});
