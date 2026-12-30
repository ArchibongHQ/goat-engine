import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(web, p), "utf8");

// Peter, 30 Dec 2026: no payment processor names on the OddxG website.
// Users see who processes payment only when they reach the payment page.
// Removing the names does not remove either processor implementation.
// Test-change-reason: the 19 Dec legal-page disclosure exception is
// superseded by Peter's 30 Dec website-wide correction.
test("website names no payment processor, checkout page still does", () => {
  const pages = readdirSync(web).filter((name) => name.endsWith(".html"));
  assert.ok(pages.includes("index.html"));
  assert.ok(pages.includes("terms.html"));
  for (const page of pages) {
    const html = read(page);
    assert.ok(!/paystack/i.test(html), page + " still names a Naira processor");
    assert.ok(!/bachs/i.test(html), page + " still names a stablecoin processor");
  }
  const terms = read("terms.html");
  assert.match(terms, /Naira card, bank and USSD/);
  assert.match(terms, /stablecoin checkout where offered/);
  assert.match(terms, /named on the payment page before you pay/);
  const checkout = readFileSync(join(web, "..", "public-app", "index.html"), "utf8");
  assert.match(checkout, /Payment provider/);
  assert.match(checkout, /Paystack/);
  assert.match(checkout, /Bachs/);
});
