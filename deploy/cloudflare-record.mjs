// Intended Cloudflare state, kept in the repo so dashboard drift
// is visible. Empty of secrets by construction: names and settings
// only, never tokens or keys. The domain stays blank until it is
// bought, and a blank domain fails every readiness reading closed
// instead of reading as configured.
export const CLOUDFLARE_RECORD = Object.freeze({
  domain: "",
  domainStatus: "domain_not_purchased",
  records: Object.freeze([]),
  edge: Object.freeze({}),
  access: Object.freeze({}),
});

const SECRET_SHAPED = /(api[_-]?key|secret|token|password)\s*[:=]\s*\S{8,}/i;
const HOSTNAME = /^(?=.{1,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/i;
const recordKey = (r) => [r?.type, r?.name, r?.content, r?.proxied === true].join("|");

function shapeProblems(label, side, problems) {
  if (!side || typeof side !== "object" || Array.isArray(side)) {
    problems.push(`${label} must be an object`); return;
  }
  if (SECRET_SHAPED.test(JSON.stringify(side))) problems.push(`${label} carries a secret shaped value`);
  const seen = new Set();
  for (const r of Array.isArray(side.records) ? side.records : []) {
    const k = recordKey(r);
    if (seen.has(k)) problems.push(`${label} duplicate record ${k}`);
    seen.add(k);
  }
  const access = side.access || {};
  if (String(access.policy || "").toLowerCase() === "bypass") {
    problems.push(`${label} access bypass policy refused`);
  }
  if (access.serviceToken === true) problems.push(`${label} access service token refused`);
}

// Compare intended state against a dated readback artefact.
// Returns named problems; ok only on an exact match. A dashboard
// record with no repo line is drift and fails, per lane 4487.
export function compareCloudflareReadback(record, readback) {
  const problems = [];
  shapeProblems("record", record, problems);
  shapeProblems("readback", readback, problems);
  if (!record?.domain || !HOSTNAME.test(record.domain)) {
    problems.push("domain_not_purchased: record domain is blank or malformed");
  }
  if (!readback?.date || Number.isNaN(Date.parse(readback.date)) || !readback?.source) {
    problems.push("readback must carry a valid date and a named source");
  }
  if (record?.domain && readback?.domain !== record.domain) {
    problems.push(`domain mismatch: record ${record.domain}, readback ${readback?.domain || "absent"}`);
  }
  const want = new Set((record?.records || []).map(recordKey));
  const got = new Set((readback?.records || []).map(recordKey));
  for (const k of want) if (!got.has(k)) problems.push(`record missing in readback: ${k}`);
  for (const k of got) if (!want.has(k)) problems.push(`drift, dashboard record with no repo line: ${k}`);
  for (const [label, a, b] of [["edge", record?.edge, readback?.edge],
                               ["access", record?.access, readback?.access]]) {
    const keys = new Set([...Object.keys(a || {}), ...Object.keys(b || {})]);
    for (const k of keys) {
      if (JSON.stringify(a?.[k]) !== JSON.stringify(b?.[k])) {
        problems.push(`${label}.${k} mismatch: record ${JSON.stringify(a?.[k])}, readback ${JSON.stringify(b?.[k])}`);
      }
    }
  }
  return { ok: problems.length === 0, problems };
}
