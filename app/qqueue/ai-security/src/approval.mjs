// Q57: human approval workflow. Requests expire, self-approval never
// counts toward quorum, every decision lands in the audit list.
export class ApprovalQueue {
  constructor({ quorum = 1, ttlMs = 24 * 3_600_000 } = {}) {
    this.quorum = quorum; this.ttlMs = ttlMs; this.items = new Map(); this.audit = [];
  }
  request({ id, action, requestedBy, summary, now = Date.now() }) {
    if (this.items.has(id)) throw new Error(`duplicate approval id ${id}`);
    const item = { id, action, requestedBy, summary, status: "pending", approvals: [], createdAt: now, expiresAt: now + this.ttlMs };
    this.items.set(id, item);
    this.audit.push({ id, event: "requested", actor: requestedBy, at: now });
    return item;
  }
  decide(id, { actor, decision, now = Date.now() }) {
    const item = this.items.get(id);
    if (!item) return { ok: false, reason: "not-found" };
    if (item.status !== "pending") return { ok: false, reason: `already-${item.status}` };
    if (now > item.expiresAt) { item.status = "expired"; this.audit.push({ id, event: "expired", actor, at: now }); return { ok: false, reason: "expired" }; }
    if (decision === "reject") {
      item.status = "rejected";
      this.audit.push({ id, event: "rejected", actor, at: now });
      return { ok: true, status: item.status };
    }
    if (actor === item.requestedBy) return { ok: false, reason: "self-approval-not-counted" };
    if (!item.approvals.includes(actor)) item.approvals.push(actor);
    this.audit.push({ id, event: "approved-by", actor, at: now });
    if (item.approvals.length >= this.quorum) item.status = "approved";
    return { ok: true, status: item.status, approvals: item.approvals.length, quorum: this.quorum };
  }
  pending(now = Date.now()) {
    return [...this.items.values()].filter((i) => i.status === "pending" && now <= i.expiresAt);
  }
}
