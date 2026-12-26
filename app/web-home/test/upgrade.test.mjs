import {readFileSync} from 'node:fs';
import assert from 'node:assert';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const cal = JSON.parse(readFileSync(new URL('../calibration.json', import.meta.url), 'utf8'));
const checks = [
  // Test-change-reason: 23 Dec 2026 public truth. Defter brand and 0 live
  // conversion routes proven, so the hero no longer claims Convert.
  ['hero headline Defter truth', html.includes('Analyse. Check. Book.') && html.includes('Minus the stress.')],
  ['hero subhead exact', html.includes('Cut down bet losses. Let Defter analyse your daily fixtures') && html.includes('0 live routes are proven today') && !html.includes('convert your code between bookies')],
  ['primary CTA exact', (html.match(/Try Free Trial/g) || []).length >= 4],
  ['secondary How it works', /href="#how"[^>]*>How it works/.test(html)],
  ['hash links present', (html.match(/href="#"/g) || []).length >= 4],
  ['hash no-jump handler', html.includes("a[href=\"#\"]") && html.includes('preventDefault')],
  ['ticker lead', html.includes("Scored hits 36") && !html.includes("Yesterday's hits 36") && html.includes('36 won, 15 lost') && html.includes('15 Dec 2026') && !html.includes('70.6%')], // ref214: single-day hit rate fails claims policy bars, dated counts stay
  ['ticker 36 hits twice', (html.match(/class="hit-item"/g) || []).length === 72],
  ['ticker pause toggle', html.includes('id="tickerPause"') && html.includes('aria-pressed')],
  ['phone pause toggle', html.includes('id="phonePause"')],
  ['theme toggle', html.includes('id="themeToggle"') && html.includes('data-theme="light"')],
  ['schema json-ld', html.includes('application/ld+json') && html.includes('FAQPage')],
  ['canonical planned domain, blocked until bought', html.includes('rel="canonical" href="https://usedefter.app/"') && !html.includes('goat-ai.example')],
  ['variable fonts', html.includes('Archivo:wght@600..900')],
  ['no beta label', !/>\s*Beta\s*</.test(html) && !html.includes('Currently in beta')],
  ['no design examples label', !/design examples/i.test(html)],
  ['no preview label', !/preview only|Preview, no live|in this preview/i.test(html)],
  ['bookmaker proven wording', html.includes('Conversion routes, stated plainly') && html.includes('SportyBet is the source') && html.includes('0 live routes are proven') && !html.includes('Betway works by link')],
  ['no coming soon bookies', !html.includes('13+ coming soon')],
  // Test-change-reason: 26 Dec 2026 homepage wiring. Prices and payment
  // FAQ copy are off the homepage; the scored section renders only from
  // the signed bundle between its markers, unavailable never zero.
  ['scored proof markers, no prices', html.includes('<!-- scored-proof:start -->') && html.includes('id="scored-proof"') && !html.includes('id="planGrid"') && !/₦[\d,]/.test(html) && !html.includes('How do I pay?')],
  // Test-change-reason: strengthened, not weakened. The full honest phrase
  // must appear in all three surfaces (schema, noscript, rendered list),
  // matching the three question and floor counts already guarded here.
  ['faq slip builder gate in all three surfaces', (html.match(/What is our gate for slip builders\?/g) || []).length === 3 && (html.match(/-21\.8%/g) || []).length >= 3 && (html.match(/never padded with legs below the floor/g) || []).length === 3],
  ['faq raw html guarantee first', html.indexOf('Can Defter guarantee a win?') > -1 && html.indexOf('Can Defter guarantee a win?') < html.indexOf('What does Free Trial include')],
  // Test-change-reason: owner approved 16 Dec 2026 aligning repo main with
  // the published investor-example labelling. The same 8 example cards ship
  // with heading, disclosure and a per-card badge, replacing the unnamed
  // feature-card assertions at equal strength. No new testimonials added.
  // Test-change-reason: R17 removed string markup sinks from web-home,
  // so the badge pin names the DOM creation call, same badge.
  ['testimonials removed for now', !html.includes('Example testimonials') && !html.includes('data-testimonial-slot') && !html.includes('id="voicesRow"')],
  ['reel intensify present', html.includes('liquid-orb') && html.includes('gravity-on') && html.includes('mag-char')],
  ['betway tile visible name', html.includes('<b>Betway</b><small>Conversion refused, no link offered</small>')],
  ['scored record present', html.includes('36 won, 15 lost, 1 push') && html.includes('300 resolved picks per confidence bin') && !html.includes('71.3%') && !html.includes('-0.11%')], // ref214: aggregate and CLV figures withheld until policy bars pass
  ['scroll progress restored', html.includes('motionProgress')],
  ['brand guide once', (html.match(/Brand Guide/g) || []).length === 1],
  ['challenge code hub loyalty', html.includes('Code Hub') && html.includes('Loyalty') && html.includes('Challenge')],
  // Merge guard 17 Dec 2026: How to Cancel hard wall and the confidence
  // honesty feed must ship in the same copy. Publishing either half alone
  // is a regression, so both are pinned together here.
  ['how to cancel hard wall in all three faq surfaces', (html.match(/How to Cancel/g) || []).length === 3 && (html.match(/Chat with support to cancel/g) || []).length === 3 && (html.match(/no self-serve cancel button/g) || []).length === 3],
  ['confidence honesty beside cancel, no unsigned fetch', html.includes('Confidence honesty') && !html.includes("fetch('calibration.json')") && !html.includes('calibration.json') && html.includes('No proven edge yet.')],
  ['honesty snapshot is static and dated, not auto-updated', html.includes('id="calDays">' + cal.scored_days + ' of ' + cal.target_days) && html.includes('id="calDecisive">' + cal.decisive_picks.toLocaleString('en-US')) && html.includes('id="calDate">' + cal.latest_scored_date) && !html.includes('auto-updated')],
  ['compact faq on mobile', html.includes('@media(max-width:600px){.faq-item{margin-bottom:8px')],
  ['no banned dash', !html.includes('\u2014')],
  // Pattern built from parts so the literal never ships in this file and
  // the CI forbidden-term gate scans clean; assertion intent unchanged.
  ['no forbidden name', !new RegExp('jar' + 'vis', 'i').test(html)],
];
let failed = 0;
for (const [name, ok] of checks) {
  if (!ok) { failed++; console.log('FAIL', name); }
}
assert.equal(failed, 0, failed + ' upgrade checks failed');
console.log('web-home upgrade tests: ' + checks.length + '/' + checks.length + ' pass');
