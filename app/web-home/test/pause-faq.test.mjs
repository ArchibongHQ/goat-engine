import {readFileSync} from 'node:fs';
import assert from 'node:assert';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const checks = [
  ['site pause is in normal flow, never fixed', !/\.motion-pause-btn\{[^}]*position:fixed/.test(html) && html.includes('motion-control-slot')],
  ['site pause has hero and footer slots', (html.match(/motion-control-slot/g) || []).length >= 2],
  ['site pause is not appended to body', !html.includes('document.body.appendChild(btn)')],
  ['phone pause reserves layout space before input and send', html.includes('<div class="chat-input"><button class="pause-toggle phone-pause"') && !html.includes('.phone-pause{position:absolute')],
  ['faq answers start hidden', html.includes("a.hidden=true") && html.includes("q.setAttribute('aria-expanded','false')")],
  ['faq click toggles hidden and aria', html.includes('panel.hidden=!open') && html.includes("btn.setAttribute('aria-expanded',open?'true':'false')")],
  ['faq deep link opens only named answer', html.includes("location.hash") && html.includes("'#faq-a-'")],
  ['undone exact reel layer absent', !html.includes('Reel exact parameters') && !html.includes('reelSquashExact') && !html.includes('reel-d-fill') && !html.includes('feDisplacementMap')],
  ['stronger effects kept', html.includes('Reel intensify') && html.includes('liquid-orb')],
  ['no provider names homepage', !/paystack|bachs/i.test(html)],
  ['testimonials removed', !html.includes('Example testimonials') && !html.includes('id="voicesRow"')],
  ['no banned dash', !html.includes('\u2014')],
];
let failed = 0;
for (const [name, ok] of checks) if (!ok) { failed++; console.log('FAIL', name); }
assert.equal(failed, 0, failed + ' pause faq checks failed');
console.log('web-home pause faq tests: ' + checks.length + '/' + checks.length + ' pass');
