// Failing-first tests for the Cloudflare intended-state record.
// The record ships with a blank domain today, so every readiness
// reading must fail closed until purchase and readback exist.
import test from "node:test";
import assert from "node:assert/strict";
import { CLOUDFLARE_RECORD, compareCloudflareReadback } from "./cloudflare-record.mjs";

const filled = {
  domain: "example.com",
  records: [
    { type: "A", name: "@", content: "192.0.2.10", proxied: true },
    { type: "CNAME", name: "www", content: "example.com", proxied: true },
  ],
  edge: { tlsMinVersion: "1.2", alwaysHttps: true, dnssec: true },
  access: { hostname: "admin.example.com", policy: "allow", serviceToken: false },
};
const readback = (over = {}) => ({
  date: "2026-12-28", source: "connector census",
  domain: "example.com",
  records: structuredClone(filled.records),
  edge: { ...filled.edge }, access: { ...filled.access }, ...over,
});

test("shipped record fails closed while domain is blank", () => {
  const r = compareCloudflareReadback(CLOUDFLARE_RECORD, readback());
  assert.equal(r.ok, false);
  assert.ok(r.problems.some((p) => p.includes("domain_not_purchased")));
});

test("matching dated readback passes", () => {
  assert.deepEqual(compareCloudflareReadback(filled, readback()), { ok: true, problems: [] });
});

test("dashboard record with no repo line is drift", () => {
  const rb = readback(); rb.records.push({ type: "TXT", name: "@", content: "x", proxied: false });
  const r = compareCloudflareReadback(filled, rb);
  assert.equal(r.ok, false);
  assert.ok(r.problems.some((p) => p.includes("drift")));
});

test("missing record, edge and access mismatch named", () => {
  const rb = readback({ records: [filled.records[0]], edge: { ...filled.edge, dnssec: false },
    access: { ...filled.access, hostname: "other.example.com" } });
  const r = compareCloudflareReadback(filled, rb);
  assert.ok(r.problems.length >= 3);
});

test("undated readback and bypass or service token refuse", () => {
  assert.equal(compareCloudflareReadback(filled, readback({ date: "" })).ok, false);
  const rb = readback({ access: { hostname: "admin.example.com", policy: "bypass", serviceToken: true } });
  const r = compareCloudflareReadback(filled, rb);
  assert.ok(r.problems.some((p) => p.includes("bypass")));
  assert.ok(r.problems.some((p) => p.includes("service token")));
});

test("secret shaped value and duplicate record refuse", () => {
  const bad = structuredClone(filled);
  bad.records.push({ type: "TXT", name: "@", content: "api_key=abcdefghijklmnop", proxied: false });
  assert.equal(compareCloudflareReadback(bad, readback()).ok, false);
  const dup = structuredClone(filled); dup.records.push({ ...filled.records[0] });
  assert.equal(compareCloudflareReadback(dup, readback()).ok, false);
});
