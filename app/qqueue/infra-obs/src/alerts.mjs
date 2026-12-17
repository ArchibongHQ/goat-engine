// Q82 alert dispatcher. Severity routing for a solo operator, wired
// to channels only when they are configured. With no channel wired an
// alert is recorded to the local sink and delivered to nobody: the
// drill proves routing without paging the operator. A channel is a
// webhook URL from env at deploy time; nothing here hardcodes one.
import { appendFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { randomUUID } from "node:crypto";
import { SEVERITY_ROUTING } from "./observability.mjs";

const CHANNEL_ENV = {
  telegram: "GOAT_ALERT_TELEGRAM_WEBHOOK",
  phone: "GOAT_ALERT_PHONE_WEBHOOK",
  "daily-digest": "GOAT_ALERT_DIGEST_WEBHOOK",
};

// A channel URL is a secret. It must ride https, so a typo cannot send
// the secret in clear text; loopback http stays for the local drill.
// A bad value fails loud at wiring time, naming the variable only.
export function channelsFromEnv(env = process.env) {
  const channels = {};
  for (const [channel, name] of Object.entries(CHANNEL_ENV)) {
    const value = env[name];
    if (!value) continue;
    let url;
    try { url = new URL(value); } catch { throw new Error(`${name} is not a valid webhook URL`); }
    const loopback = ["127.0.0.1", "localhost", "::1"].includes(url.hostname);
    if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) {
      throw new Error(`${name} must be an https webhook URL (loopback http drill excepted)`);
    }
    channels[channel] = value;
  }
  return channels;
}

export function createAlertDispatcher({ sinkPath = null, channels = {}, fetchImpl = fetch, now = () => new Date(), timeoutMs = 5000 } = {}) {
  const records = new Map();
  return {
    async dispatch({ severity, title, runbook, detail = "" } = {}) {
      const route = SEVERITY_ROUTING[severity];
      if (!Array.isArray(route)) throw new Error(`bad severity ${severity}`);
      if (!title) throw new Error("alert title required");
      if (!runbook) throw new Error("alert runbook required: an alert with no action is noise");
      const record = {
        id: `alert-${randomUUID()}`, severity, title, runbook, detail,
        at: now().toISOString(), wouldRouteTo: [...route],
        deliveredTo: [], failures: [], ackedBy: null, ackedAt: null,
      };
      // Channels run side by side, each with its own timeout. One hung
      // webhook must not hold the other channel, the sink row, or the
      // caller. Failures name the channel and the reason only; the
      // secret URL never enters the record.
      const wired = route.filter((channel) => channels[channel]);
      const outcomes = await Promise.all(wired.map(async (channel) => {
        try {
          const r = await fetchImpl(channels[channel], {
            method: "POST", headers: { "content-type": "application/json" },
            body: JSON.stringify({ severity, title, runbook, detail }),
            signal: AbortSignal.timeout(timeoutMs),
          });
          return r?.ok ? { channel } : { channel, reason: `http_${r?.status ?? "unknown"}` };
        } catch (e) {
          return { channel, reason: e?.name === "TimeoutError" || e?.name === "AbortError" ? "timeout" : "send_failed" };
        }
      }));
      for (const o of outcomes) {
        if (o.reason) record.failures.push(o); else record.deliveredTo.push(o.channel);
      }
      record.delivered = record.deliveredTo.length > 0;
      records.set(record.id, record);
      if (sinkPath) {
        mkdirSync(dirname(sinkPath), { recursive: true });
        appendFileSync(sinkPath, JSON.stringify(record) + "\n");
      }
      return { ...record, recorded: true };
    },
    ack(id, by) {
      const record = records.get(id);
      if (!record) return { acked: false, reason: "unknown_alert" };
      if (!String(by ?? "").trim()) return { acked: false, reason: "ack_by_required" };
      if (record.ackedBy) return { acked: false, reason: "already_acked", ackedBy: record.ackedBy, ackedAt: record.ackedAt };
      record.ackedBy = by;
      record.ackedAt = now().toISOString();
      return { acked: true, id, ackedBy: by, ackedAt: record.ackedAt };
    },
    list: () => [...records.values()],
  };
}
