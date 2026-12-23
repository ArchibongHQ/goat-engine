import assert from 'node:assert';
import { readFileSync, existsSync } from 'node:fs';
const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const pages = ['index.html','terms.html','privacy.html','refund.html','responsible.html','claims-policy.html','subprocessors.html','ledger.html'];
const all = Object.fromEntries(pages.map((p) => [p, read(p)]));
const visible = (s) => s.replace(/<(script|style)[^>]*>[\s\S]*?<\/\1>/gi, ' ').replace(/<[^>]+>/g, ' ');
let failed = 0;
const check = (name, ok) => { if (!ok) { failed++; console.error('FAIL', name); } };
for (const [name, html] of Object.entries(all)) {
  const text = visible(html);
  check(name + ' Defter brand, no old brand', !/\bGOAT\b/.test(text) && !/usegoatai/i.test(html));
  check(name + ' no beta or shell label', !/\bbeta\b/i.test(text) && !/\(shell\)/i.test(text));
  check(name + ' no placeholder brackets', !/\[[A-Z][A-Z /-]{3,}\]/.test(text) && !/DRAFT, lawyer later/.test(text));
  check(name + ' no example testimonials', !/example testimonial/i.test(text) && !/data-testimonial-slot/.test(html));
  check(name + ' canonical and social card', html.includes('rel="canonical"') && html.includes('property="og:title"') && html.includes('name="twitter:card"') && html.includes('name="description"'));
  check(name + ' no em dash', !html.includes('\u2014'));
}
const home = all['index.html']; const homeText = visible(home);
check('conversion truth stated', ['SportyBet is the source','Bet9ja','1xBet','BetKing','MSport','Betano','Premier Bet','local shape only','Betway conversion is refused','no Betway link is offered','0 live routes are proven'].every((s) => homeText.includes(s)));
check('no unproven conversion claim', !/convert your code between bookies/i.test(homeText) && !/Done, converted/i.test(homeText) && !/8 conversion|20\+ bookies|Betway works by link/i.test(homeText));
check('referral give 3 get 3 up to 10 friends never cash', /Give 3 days, get 3 days/.test(homeText) && /up to 10 friends/.test(homeText) && /never cash/i.test(homeText));
check('support in-app thread reference shape', homeText.includes('in-app support thread') && homeText.includes('SUP-YYYYMMDD-0000'));
check('sky brand colour, no old green', home.includes('#2E96FF') && !/#22c55e|#4ade80/i.test(home));
check('faq hidden and pause present', home.includes('Pause motion') && home.includes('aria-expanded'));
check('robots and sitemap exist', existsSync(new URL('../robots.txt', import.meta.url)) && existsSync(new URL('../sitemap.xml', import.meta.url)));
if (existsSync(new URL('../robots.txt', import.meta.url))) {
  const robots = read('robots.txt');
  check('robots private noindex paths', ['/admin/','/app/','/dashboard/','/support/'].every((s) => robots.includes('Disallow: ' + s)) && robots.includes('Sitemap:'));
}
const measurement = read('MEASUREMENT.md');
check('analytics aggregate only, recording off', /aggregate/i.test(measurement) && /session recording is off/i.test(measurement) && /no personal data/i.test(measurement));
assert.equal(failed, 0, failed + ' public truth checks failed');
console.log('web-home public truth tests: pass');
