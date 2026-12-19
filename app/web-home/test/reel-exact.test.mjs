import {readFileSync} from 'node:fs';
import assert from 'node:assert';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const checks = [
  // Reel 2 exact parameters, browser review 19 Dec 2026.
  ['toggle squash 320ms scaleX 1.38', html.includes('reelSquashExact 320ms') && html.includes('scaleX(1.38)')],
  ['magnetic button clamp spring', html.includes('Math.max(-14,Math.min(14') && html.includes('mvx*=.72')],
  ['tab pill stretch 1.45', html.includes('scaleX(1.45)')],
  ['skeleton reveal 650ms', html.includes('reelSkeletonReveal 650ms')],
  ['button progress morph 420ms', html.includes('transform 420ms') && html.includes('.btn.reel-progress')],
  ['origin menu 240ms', html.includes('animation-duration:240ms')],
  ['search expand 460ms', html.includes('max-width 460ms')],
  ['velocity tilt clamp 14', html.includes('Math.max(-14,Math.min(14,(window.scrollY-lastY)')],
  ['hold confirm app only', html.includes('Hold to') && html.includes('never on this homepage') && !html.includes('hold-confirm')],
  ['liquid heart rejected, D fill', html.includes('reel-d-fill') && !/heart/i.test(html.split('Reel exact parameters')[1].split('</style>')[0].replace('liquid heart rejected literal, decisive D fill instead',''))],
  // Reel 1 exact parameters. Infinite zoom not shown, rejected.
  ['exploded pinned 200vh gaps 28 labels 80 snap 600', html.includes('stack-runway{height:200vh}') && html.includes('gap:28px') && html.includes('80px 28px') && html.includes('transition:transform 600ms')],
  ['before after divider 2 handle 44', html.includes('.ba-line{width:2px') && html.includes('::-webkit-slider-thumb{width:44px;height:44px')],
  ['liquid displacement 90 pinned 150', html.includes('feDisplacementMap') && html.includes('90*Math.sin') && html.includes('window.innerHeight*1.5')],
  ['particle cursor 120 displace 40', html.includes('cursorR=120*') && html.includes('*40*(')],
  ['dither pitch 11 radial streak', html.includes('gy+=11') && html.includes('gx+=11')],
  ['magnetic type radius 140 translate 48 rotate 18', html.includes('1-d/140)*48') && html.includes('Math.min(18,dx/d*f*.375)')],
  ['spotlight radius 180 lerp .18 hard edge', html.includes('circle 180px') && html.includes('(tx-sx)*.18') && html.includes('179px,transparent 180px')],
  ['gravity restitution stagger 60', html.includes('gravDropExact') && html.includes('var(--i)*60ms') && html.includes('translateY(-40px)')],
  ['split flap 70ms stagger 60 settle', html.includes('animation-duration:70ms') && html.includes('},70)},i*60)') && html.includes('++n>17')],
  ['no sneaker copy', !/sneaker/i.test(html)],
  ['no provider names homepage', !/paystack|bachs/i.test(html)],
  ['no example testimonials', !html.includes('Example testimonials')],
  ['dead testimonial JS hooks deleted', !html.includes('var VOICES=') && !html.includes('voicesTrack') && !html.includes('voicesRow') && !html.includes('Example testimonial') && !html.includes('Pause testimonials')],
  ['pause pill hero note gutter mobile', html.includes('.hero-note{max-width:min(520px,calc(100vw - 184px))}')],
  ['bottom safe padding', html.includes('scroll-padding-bottom:calc(88px + env(safe-area-inset-bottom,0px))') && html.includes('body{padding-bottom:calc(88px + env(safe-area-inset-bottom,0px))}') && html.includes('.hero{padding-bottom:calc(112px + env(safe-area-inset-bottom,0px))}')],
  ['no banned dash', !html.includes('\u2014')],
];
let failed = 0;
for (const [name, ok] of checks) if (!ok) { failed++; console.log('FAIL', name); }
assert.equal(failed, 0, failed + ' reel exact checks failed');
console.log('web-home reel exact tests: ' + checks.length + '/' + checks.length + ' pass');
