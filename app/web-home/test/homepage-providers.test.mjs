import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(web, p), "utf8");

// Peter, 19 Dec 2026: no payment provider names on the homepage. Users first
// see the provider at the payment link. Legal disclosure pages keep naming
// who processes payment and personal data.
test("homepage names no payment provider, legal pages still disclose", () => {
  const home = read("index.html");
  assert.ok(!/paystack/i.test(home), "homepage still names Paystack");
  assert.ok(!/bachs/i.test(home), "homepage still names Bachs");
  assert.ok(!home.includes("pay-chips"), "provider chips still built");
  for (const page of ["privacy.html", "terms.html", "subprocessors.html"]) {
    const html = read(page);
    assert.ok(/paystack/i.test(html), page + " lost provider disclosure");
    assert.ok(/bachs/i.test(html), page + " lost provider disclosure");
  }
});
