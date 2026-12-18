import {readFileSync} from 'node:fs';
import assert from 'node:assert';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
// R17: web-home renders with DOM nodes and textContent only. A string
// markup sink is one future data source away from injection, so the
// whole class stays out of this file, not just the unsafe instances.
// Sink names are built from parts so this guard file itself scans clean.
const sinks = ['inner' + 'HTML', 'outer' + 'HTML',
  'insertAdjacent' + 'HTML', 'document' + '.write', 'src' + 'doc'];
for (const sink of sinks) {
  assert(!html.includes(sink), 'no ' + sink + ' sink in web-home');
}
assert(html.includes('textContent'), 'text rendering stays in use');
console.log('web-home innerhtml tests: ' + (sinks.length + 1) + '/' +
  (sinks.length + 1) + ' pass');
