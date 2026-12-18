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
// A bad value fails loud at wiring time, naming the label only. The
// guard runs on every wiring path, not just env: a channels map handed
// straight to the dispatcher gets the same check.
function checkedChannelUrl(value, label) {
  if (typeof value !== "string" || !value.trim()) {
    throw new Error(`${label} is not a valid webhook URL`);
  }
  let url;
  try { url = new URL(value.trim()); } catch { throw new Error(`${label} is not a valid webhook URL`); }
  const loopback = ["127.0.0.1", "localhost", "::1", "[::1]"].includes(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) {
    throw new Error(`${label} must be an https webhook URL (loopback http drill excepted)`);
  }
  return value.trim();
}

export function channelsFromEnv(env = process.env) {
  if (!env || typeof env !== "object") throw new Error("env must be an object");
  const channels = {};
  for (const [channel, name] of Object.entries(CHANNEL_ENV)) {
    const value = env[name];
    if (value === undefined || value === "") continue;
    channels[channel] = checkedChannelUrl(value, name);
  }
  return channels;
}

function copyRecord(record) {
  return {
    ...record,
    wouldRouteTo: [...record.wouldRouteTo],
    deliveredTo: [...record.deliveredTo],
    failures: record.failures.map((f) => ({ ...f })),
  };
}

export function createAlertDispatcher({ sinkPath = null, channels = {}, fetchImpl = fetch, now = () => new Date(), timeoutMs = 5000 } = {}) {
  if (!channels || typeof channels !== "object" || Array.isArray(channels)) {
    throw new Error("channels must be an object keyed by channel name");
  }
  // Copy and check at wiring time. An unknown channel name is a typo
  // that would deliver to nobody, so it fails here, not at page time.
  const wiredChannels = {};
  for (const [channel, value] of Object.entries(channels)) {
    if (!Object.hasOwn(CHANNEL_ENV, channel)) throw new Error(`unknown alert channel ${channel}`);
    wiredChannels[channel] = checkedChannelUrl(value, `channel ${channel}`);
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new Error("timeoutMs must be a finite number above 0");
  }
  if (typeof fetchImpl !== "function") throw new Error("fetchImpl must be a function");
  if (typeof now !== "function") throw new Error("now must be a function");
  if (sinkPath !== null && (typeof sinkPath !== "string" || !sinkPath.trim())) {
    throw new Error("sinkPath must be a non-empty string or null");
  }
  const stamp = () => {
    const at = now();
    if (!(at instanceof Date) || Number.isNaN(at.getTime())) {
      throw new Error("now must return a valid Date");
    }
    return at.toISOString();
  };
  const records = new Map();
  return {
    async dispatch({ severity, title, runbook, detail = "" } = {}) {
      const route = SEVERITY_ROUTING[severity];
      if (!Array.isArray(route)) throw new Error(`bad severity ${severity}`);
      if (typeof title !== "string" || !title.trim()) throw new Error("alert title required");
      if (typeof runbook !== "string" || !runbook.trim()) {
        throw new Error("alert runbook required: an alert with no action is noise");
      }
      if (typeof detail !== "string") throw new Error("alert detail must be a string");
      title = title.trim();
      runbook = runbook.trim();
      const record = {
        id: `alert-${randomUUID()}`, severity, title, runbook, detail,
        at: stamp(), wouldRouteTo: [...route],
        deliveredTo: [], failures: [], ackedBy: null, ackedAt: null,
      };
      // Channels run side by side, each with its own timeout. One hung
      // webhook must not hold the other channel, the sink row, or the
      // caller. Failures name the channel and the reason only; the
      // secret URL never enters the record.
      const wired = route.filter((channel) => wiredChannels[channel]);
      const outcomes = await Promise.all(wired.map(async (channel) => {
        try {
          const r = await fetchImpl(wiredChannels[channel], {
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
      return { ...copyRecord(record), recorded: true };
    },
    ack(id, by) {
      const record = records.get(id);
      if (!record) return { acked: false, reason: "unknown_alert" };
      if (typeof by !== "string" || !by.trim()) return { acked: false, reason: "ack_by_required" };
      if (record.ackedBy) return { acked: false, reason: "already_acked", ackedBy: record.ackedBy, ackedAt: record.ackedAt };
      record.ackedBy = by.trim();
      record.ackedAt = stamp();
      return { acked: true, id, ackedBy: record.ackedBy, ackedAt: record.ackedAt };
    },
    list: () => [...records.values()].map(copyRecord),
  };
}
