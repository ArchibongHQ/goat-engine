# ADR 0002: Cloudflare Tunnel plus Access for admin

Status: approved 17 Dec 2026 (Q66). Deploy gated on hosting, not on a decision.
Context: admin must never be public, no inbound ports on the host, solo
operator, zero spend until launch gates.
Decision: Cloudflare Tunnel plus Access in front of admin and origin.
Headscale is the recorded fallback.
Consequences: edge checklist Q72 applies, free plan limits must be
verified at deploy, origin locked to the tunnel.
Revisit trigger: tunnel or Access limits bite, or seat cost appears.
