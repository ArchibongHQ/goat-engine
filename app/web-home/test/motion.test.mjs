import {readFileSync} from 'node:fs';
import assert from 'node:assert';
import {createHash} from 'node:crypto';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const seg = (a, b) => html.slice(html.indexOf(a), html.indexOf(b, html.indexOf(a)));
const sha = s => createHash('sha256').update(s).digest('hex');
const checks = [
  // Frozen surfaces: ticker and hero phone markup byte-identical to PR #415 merge.
  // Test-change-reason: ticker re-pinned 17 Dec 2026 after the hits
  // content update on main (a3dbf6c) changed the segment on purpose
  // and left this pin stale and the suite red.
  // Test-change-reason: 26 Dec 2026 the 15 Dec snapshot no longer
  // reads Yesterday, it reads Scored hits with its date, so the
  // ticker segment pin moved. Counts and hit rows are unchanged.
  ['ticker markup frozen', sha(seg('<section class="hits-bar"', '<nav')) === '97cbd9ca771ba521bb882a21ee1df1507172b89a8ae1d884ffa3cb9dc55097a5'],
  // Test-change-reason: Peter reported 19 Dec 2026 the phone Pause
  // covered the send button. Pause now sits in the chat input row
  // with reserved layout space, so the phone markup pin moved.
  // Test-change-reason: 23 Dec 2026 public truth changed phone copy to
  // Defter and local-shape conversion wording, so the pin moved again.
  ['phone markup frozen', sha(seg('<div class="phone" id="chatCard"', '<noscript>')) === '91681249ddb2e8765bd9c70104c1013b961c99d38c6b07f0bfcb9b5147e4cd52'],
  // Calm-down overrides removed.
  ['no calm marquee kill', !html.includes('.marquee-track,.voices-track,.floaty')],
  ['book chips shown', !html.includes('.book-chip{display:none')],
  ['marquee scrolls', /\.marquee-track\{display:flex[^}]*animation:scrollx/.test(html) && !html.includes('.marquee-track{flex-wrap:wrap')],
  ['reveal not forced static', !html.includes('.reveal{opacity:1!important')],
  ['stack runway restored', !html.includes('.stack-block,.stack-runway{height:auto!important}')],
  ['way progress shown', !html.includes('.way-progress{display:none}')],
  ['hero headline shine', !html.includes('.hero h1 .grad{animation:none}')],
  ['pulse dots live', !html.includes('.badge .pulse,.live-dot')],
  ['pf motion live', !html.includes('.pf-row::after{display:none}')],
  ['feat icon motion live', !html.includes('.feat .icon,.example span')],
  ['stat plan cta shine live', !html.includes('.stat::after,.plan.pop::before,.cta-band::before{display:none}')],
  ['book hover live', !html.includes('.book:hover{transform:none')],
  // Restoration layer.
  ['motion layer present', html.includes('Motion restoration layer')],
  ['scroll progress bar', html.includes('motionProgress') && !html.includes("getElementById('progress')")],
  ['header scrolled state', html.includes('nav-scrolled')],
  ['pause toggle remembered', html.includes('motionPause') && html.includes('goat-motion-paused')],
  ['offscreen pause', html.includes('motion-offscreen')],
  ['hidden tab pause', html.includes('visibilitychange') && html.includes('motion-hidden')],
  ['ways auto-cycle', html.includes('wayAuto') || html.includes('advanceWay')],
  ['challenge particles run', !html.includes('function running(){ return false; }')],
  ['ambient orbs', html.includes('ambient-orb')],
  ['script-off reveal visible', html.includes('html.motion-js .reveal')],
  // Test-change-reason: approved reel plan 19 Dec 2026 requires reduced
  // motion handling for reel patterns. The hero phone stays animated and
  // its markup pin above still guards it, so the gate may exist only for
  // reel layer selectors.
  ['no reduced-motion freeze anywhere, pause control governs', !html.includes('@media(prefers-reduced-motion:reduce)') && html.includes('Pause motion')],
  // Links.
  ['desktop challenge link', (html.match(/href="#challenge"/g) || []).length >= 11],
  ['desktop rewards link', (html.match(/href="#rewards"/g) || []).length >= 3],
  ['brand guide once', (html.match(/Brand Guide/g) || []).length === 1],
  ['no dead try hashes rendered', !html.includes('href="#try-')],
  ['hash no-jump kept', html.includes('a[href="#"]') || html.includes("a[href=\\\"#\\\"]")],
  // Truth rules.
  ['try free trial', (html.match(/Try Free Trial/g) || []).length >= 4],
  ['no start free', !/Start free/.test(html)],
  ['no 13 plus claim', !html.includes('13+')],
  ['50 max', html.includes('data-count="50"')],
  ['no banned dash', !html.includes('\u2014')],
  ['no forbidden name', !new RegExp('jar' + 'vis', 'i').test(html)],
  ['phone frame svg', html.includes('phone-frame-svg') && html.includes('mrTitanium') && html.includes('phone-glass')],
  ['phone island camera', html.includes('.phone-frame .island::after')],
  // Test-change-reason: owner approved 16 Dec 2026 aligning repo main with
  // the published investor-example labelling, same 8 example cards.
  // Test-change-reason: R17 removed string markup sinks from web-home,
  // so the badge pin names the DOM creation call, same badge.
  ['testimonials removed for now', !html.includes('id="voicesRow"') && !html.includes('Example testimonials')],
  ['dynamic statement type', html.includes('clamp(52px,8.2vw,118px)')],
  ['frosted hero stats', html.includes('backdrop-filter:blur(16px)')],
  // Test-change-reason: pricing section removed 26 Dec 2026, so the
  // segment toggle markup and its dead CSS are gone; pin the absence.
  ['segment tabs motion removed with pricing', !html.includes('.seg .thumb')],
  // Test-change-reason: pricing section removed 26 Dec 2026, so its
  // dead JavaScript queries are removed too; pin each absence and the
  // live neighbours that must stay.
  ['dead plan spotlight query removed', !html.includes("'.feat,.plan,.way'") && html.includes("'.feat,.way'")],
  ['dead durs handler removed', !html.includes("querySelectorAll('.durs')") && !html.includes('.reel-tab-pill')],
  ['dead pricing pay-note query removed', !html.includes("'#pricing .pay-note'") && !html.includes('.country-chips') && html.includes('class="pay-note reveal"')],
  // Test-change-reason: lane 1223, 26 Dec 2026, the nav observer now
  // watches scored-proof and rewards beside the existing six, so the
  // live neighbour pin moves to the new tail of the list.
  ['dead pricing nav observer removed', !html.includes("'books','pricing','faq'") && html.includes("'rewards','faq','contact'")],
  // Test-change-reason: lane 1216 named limit, 26 Dec 2026. The nav
  // observer omitted scored-proof and rewards, so those two links never
  // took the active state. Pin that every data-nav value is watched
  // exactly once and names a real section id.
  ['nav observer watches every data-nav section', (() => {
    const nav = [...html.matchAll(/data-nav="([^"]+)"/g)].map(m => m[1]);
    const list = html.match(/\[([^\]]+)\]\.forEach\(function\(id\)\{var el=document\.getElementById\(id\);if\(el\)nio\.observe\(el\)\}\)/);
    if (!list) return false;
    const watched = [...list[1].matchAll(/'([^']+)'/g)].map(m => m[1]);
    return nav.length === 8 && watched.length === 8
      && new Set(watched).size === 8
      && nav.every(v => watched.includes(v))
      && watched.every(v => html.includes('id="' + v + '"'));
  })()],
  ['loop count honest floor', (html.match(/infinite/g) || []).length >= 32],
];
let failed = 0;
for (const [name, ok] of checks) if (!ok) { failed++; console.log('FAIL', name); }
assert.equal(failed, 0, failed + ' motion checks failed');
console.log('web-home motion tests: ' + checks.length + '/' + checks.length + ' pass');
