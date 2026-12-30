import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const web = join(here, "..");
const repo = join(web, "..", "..");
const read = (p) => readFileSync(p, "utf8");
const EM = String.fromCharCode(8212);
const BANNED = new RegExp(["jar", "vis"].join(""), "i");

const legal = [
  ["PRIVACY-DRAFT.md", "privacy.html"],
  ["TERMS-DRAFT.md", "terms.html"],
  ["REFUND-DRAFT.md", "refund.html"],
  ["RESPONSIBLE-USE-DRAFT.md", "responsible.html"],
  ["SUBPROCESSORS-DRAFT.md", "subprocessors.html"],
];

// Test-change-reason: 23 Dec 2026 public truth. One dated record shape,
// blocked legal facts named plainly, bracket placeholders removed, and no
// lawyer state invented. Same strength: every page must carry the record.
test("legal pages: one dated record, blocked facts named, no placeholders", () => {
  for (const [src, page] of legal) {
    const md = read(join(repo, "app/legal", src));
    assert.ok(md.includes("Record: 23 December 2026"), src + " missing dated record");
    assert.ok(md.includes("Blocked legal facts:"), src + " missing blocked facts");
    assert.ok(!/\[[A-Z][A-Z /-]{2,}\]/.test(md), src + " placeholder bracket remains");
    const html = read(join(web, page));
    assert.ok(html.includes("Record: 23 December 2026"), page);
    assert.ok(html.includes("No lawyer opinion is claimed"), page);
    assert.ok(html.includes("SUP-YYYYMMDD-0000"), page + " support thread shape");
    assert.ok(!/\bGOAT\b/.test(html), page + " old brand");
    assert.ok(!html.includes(EM), page + " em dash");
    assert.ok(!BANNED.test(html), page);
  }
});

test("claims policy page carries the pack copy and the stricter bars", () => {
  const html = read(join(web, "claims-policy.html"));
  for (const s of [
    "300 resolved picks",
    "30 scored days",
    "confidence interval",
    "80 percent",
    "Wins and losses print together, dated",
    "written permission on file",
    "No testimonial is published today",
    "No pick is a guaranteed win. 18+.",
  ]) assert.ok(html.includes(s), "claims page missing: " + s);
  assert.ok(!html.includes(EM) && !BANNED.test(html));
});

test("ledger page is generated from real scored records, figures withheld below bars", () => {
  const cal = JSON.parse(read(join(web, "calibration.json")));
  const ticker = JSON.parse(read(join(here, "fixtures/ticker-hits-2026-12-15.json")));
  const html = read(join(web, "ledger.html"));
  assert.ok(html.includes(cal.latest_scored_date), "latest scored date");
  assert.ok(html.includes(cal.scored_days + " of " + cal.target_days), "scored days bar count");
  assert.ok(html.includes(cal.decisive_picks.toLocaleString("en-GB")), "decisive picks");
  assert.ok(html.includes(cal.wins.toLocaleString("en-GB")) && html.includes(cal.losses.toLocaleString("en-GB")), "wins and losses together");
  assert.ok(html.includes(ticker.summary.n_win + " won") && html.includes(ticker.summary.n_loss + " lost") && html.includes(ticker.summary.n_push + " push"), "dated edition");
  assert.ok(html.includes(cal.clv_coverage_pct + " percent") || html.includes(cal.clv_coverage_pct + "%"), "CLV coverage");
  assert.ok(html.includes("80"), "CLV bar");
  assert.ok(/not printed yet/i.test(html), "hit rate withheld below bars");
  assert.ok(!html.includes(String(cal.hit_rate_pct)), "hit rate figure must not print below bars");
  assert.ok(!html.includes(String(cal.claimed_confidence_pct)), "claimed confidence figure must not print below bars");
  assert.ok(!html.includes(EM) && !BANNED.test(html));
});

test("homepage links legal, claims, ledger and per-number evidence", () => {
  const html = read(join(web, "index.html"));
  for (const href of ["privacy.html", "terms.html", "refund.html", "responsible.html", "claims-policy.html", "ledger.html"]) {
    assert.ok(html.includes('href="' + href + '"') || html.includes('href="' + href + "#"), "homepage missing link " + href);
  }
  for (const anchor of ["ledger.html#edition-2026-12-15", "ledger.html#scored-days", "ledger.html#decisive-picks", "claims-policy.html#evidence-index"]) {
    assert.ok(html.includes(anchor), "homepage missing evidence link " + anchor);
  }
  assert.ok(existsSync(join(web, "tools/generate_public_pages.py")), "generator exists");
});

test("ledger page carries a dated chart from repo calibration data, figures withheld below bars", () => {
  const cal = JSON.parse(read(join(web, "calibration.json")));
  const ticker = JSON.parse(read(join(here, "fixtures/ticker-hits-2026-12-15.json")));
  const html = read(join(web, "ledger.html"));
  assert.ok(html.includes('id="dated-chart"'), "dated chart section");
  assert.ok(html.includes("<svg"), "chart is drawn, not only prose");
  assert.ok(html.includes(ticker.date), "edition date on chart");
  assert.ok(html.includes(cal.latest_scored_date), "latest scored date on chart");
  assert.ok(html.includes(cal.updated_at.slice(0, 10)), "calibration update date on chart");
  assert.ok(html.includes(cal.scored_days + " of " + cal.target_days), "scored days count");
  assert.ok(html.includes(ticker.summary.n_win + " won") && html.includes(ticker.summary.n_loss + " lost"), "edition wins and losses together");
  assert.ok(html.includes(cal.wins.toLocaleString("en-GB") + " won") && html.includes(cal.losses.toLocaleString("en-GB") + " lost"), "cumulative wins and losses together");
  assert.ok(!html.includes(String(cal.hit_rate_pct)), "hit rate figure must not print below bars");
  assert.ok(!html.includes(String(cal.claimed_confidence_pct)), "claimed confidence figure must not print below bars");
  assert.ok(!html.includes(EM) && !BANNED.test(html));
});

test("dated chart generator escapes text values and clamps bar widths", () => {
  const gen = read(join(web, "tools/generate_public_pages.py"));
  assert.ok(gen.includes('latest = html.escape(str(cal["latest_scored_date"]))'), "latest date escaped");
  assert.ok(gen.includes('edition = html.escape(str(ticker["date"]))'), "edition date escaped");
  assert.ok(gen.includes("min(100.0, max(0.0"), "bar widths clamped");
});
