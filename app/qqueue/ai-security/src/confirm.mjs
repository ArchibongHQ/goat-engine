// Q48: confirmation integrity. A confirmation token is bound to one action,
// one payload hash, one actor, a short expiry and a single use. The key is
// injected by the caller from the vault at runtime; never stored here.
import { createHmac, createHash, randomUUID, timingSafeEqual } from "node:crypto";
import { appendFileSync, existsSync, fsyncSync, mkdirSync, openSync, readFileSync } from "node:fs";
import { dirname } from "node:path";

export const payloadHash = (payload) => createHash("sha256").update(JSON.stringify(payload ?? null)).digest("hex");

export class ConfirmationStore {
  // usedStorePath makes single-use survive a restart: redeemed ids are
  // appended and fsynced before success returns, and reloaded on start.
  constructor({ key, ttlMs = 5 * 60_000, usedStorePath = null } = {}) {
    if (!key) throw new Error("confirmation key must be injected");
    this.key = key; this.ttlMs = ttlMs; this.used = new Set();
    this.usedStorePath = usedStorePath;
    if (usedStorePath) {
      mkdirSync(dirname(usedStorePath), { recursive: true });
      if (existsSync(usedStorePath))
        for (const line of readFileSync(usedStorePath, "utf8").split("\n"))
          if (line.trim()) this.used.add(line.trim());
    }
  }
  markUsed(id) {
    this.used.add(id);
    if (this.usedStorePath) {
      appendFileSync(this.usedStorePath, id + "\n");
      fsyncSync(openSync(this.usedStorePath, "r"));
    }
  }
  issue({ action, payload, actor, now = Date.now() }) {
    const body = { id: randomUUID(), action, actor, hash: payloadHash(payload), exp: now + this.ttlMs };
    const encoded = Buffer.from(JSON.stringify(body)).toString("base64url");
    const sig = createHmac("sha256", this.key).update(encoded).digest("base64url");
    return `${encoded}.${sig}`;
  }
  redeem(token, { action, payload, actor, now = Date.now() }) {
    const [encoded, sig] = String(token).split(".");
    if (!encoded || !sig) return { ok: false, reason: "malformed" };
    const expected = createHmac("sha256", this.key).update(encoded).digest("base64url");
    const a = Buffer.from(sig), b = Buffer.from(expected);
    if (a.length !== b.length || !timingSafeEqual(a, b)) return { ok: false, reason: "bad-signature" };
    let body; try { body = JSON.parse(Buffer.from(encoded, "base64url").toString()); } catch { return { ok: false, reason: "malformed" }; }
    if (now > body.exp) return { ok: false, reason: "expired" };
    if (this.used.has(body.id)) return { ok: false, reason: "already-used" };
    if (body.action !== action) return { ok: false, reason: "action-mismatch" };
    if (body.actor !== actor) return { ok: false, reason: "actor-mismatch" };
    if (body.hash !== payloadHash(payload)) return { ok: false, reason: "payload-mismatch" };
    this.markUsed(body.id);
    return { ok: true, id: body.id };
  }
}
