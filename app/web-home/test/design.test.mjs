import {readFileSync} from 'node:fs';import assert from 'node:assert';
const css=readFileSync(new URL('../../ui/tokens.css',import.meta.url),'utf8');
const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const tok=JSON.parse(readFileSync(new URL('../../ui/tokens.json',import.meta.url),'utf8'));
assert(css.includes('cubic-bezier(0.23,1,0.32,1)'),'ease-out token');
assert(css.includes('scale(.96)'),'press scale');
assert(tok.target.minPx>=44&&tok.motion.pressScale===0.96);
// Published website (single-file export). The old private shell carried
// noindex; the published site must not. Final-state investor copy carries
// no added labels (Peter decision 16 Dec 2026, D10), so the old labelled
// proof assertion is replaced by a no-label assertion of equal strength.
assert(!html.includes('noindex'),'published site is indexable');
assert(!/design examples/i.test(html),'no design-example labels in final copy');
// Test-change-reason: owner approved 16 Dec 2026 aligning repo main with
// the published investor-example labelling, replacing the unnamed-card pin
// at equal strength: heading, disclosure and per-card badge must all ship.
assert(html.includes('data-testimonial-slot="filled"'),'testimonial slot value');
// Test-change-reason: R17 removed string markup sinks from web-home,
// so the badge pin names the DOM creation call, same badge.
assert(html.includes('Example testimonials for investors.')&&html.includes('Illustrative examples only, not real subscriber quotes.')&&html.includes("el('span','voice-tier','Example testimonial')"),'investor example heading, disclosure and per-card badge');
assert(html.includes('18+'),'18+ present');
assert(/no (pick|selection|code)[^<]*is a guaranteed win/i.test(html),'truthful description');
assert(html.includes('Code Hub'),'Code Hub present');
assert((html.match(/Brand Guide/g)||[]).length===1,'Brand Guide footer only, exactly once');
assert(!html.includes('\u2014'),'no banned dash character');
console.log('web-home design tests: 12/12 pass');
