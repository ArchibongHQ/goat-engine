// Q82 alert dispatcher. Severity routing for a solo operator, wired
// to channels only when they are configured. With no channel wired an
// alert is recorded to the local sink and delivered to nobody: the
// drill proves routing without paging the operator. A channel is a
// webhook URL from env at deploy time; nothing here hardcodes one.
import { appendFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { randomUUID } from "node:crypto";
import { SEVERITY_ROUTING } from "./observability.mjs";

export function channelsFromEnv(env = process.env) {
  const channels = {};
  if (env.GOAT_ALERT_TELEGRAM_WEBHOOK) channels.telegram = env.GOAT_ALERT_TELEGRAM_WEBHOOK;
  if (env.GOAT_ALERT_PHONE_WEBHOOK) channels.phone = env.GOAT_ALERT_PHONE_WEBHOOK;
  if (env.GOAT_ALERT_DIGEST_WEBHOOK) channels["daily-digest"] = env.GOAT_ALERT_DIGEST_WEBHOOK;
  return channels;
}

export function createAlertDispatcher({ sinkPath = null, channels = {}, fetchImpl = fetch, now = () => new Date() } = {}) {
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
        deliveredTo: [], ackedBy: null, ackedAt: null,
      };
      for (const channel of route) {
        const url = channels[channel];
        if (!url) continue;
        try {
          const r = await fetchImpl(url, {
            method: "POST", headers: { "content-type": "application/json" },
            body: JSON.stringify({ severity, title, runbook, detail }),
          });
          if (r?.ok) record.deliveredTo.push(channel);
        } catch { /* recorded below; a dead channel must not lose the alert */ }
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
      record.ackedBy = by;
      record.ackedAt = now().toISOString();
      return { acked: true, id, ackedBy: by, ackedAt: record.ackedAt };
    },
    list: () => [...records.values()],
  };
}
