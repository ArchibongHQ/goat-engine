// PROD-040: skip guardrail copy scan for CP-41 to CP-48.
// Scans visible copy only. Script and style bodies are stripped first,
// so code such as a template placeholder never counts as public copy.
// A hit is either a violation or a review item. Review items are real
// copy a person must judge, for example a dollar prize value, which is
// not dollar pricing. Nothing here edits copy.
// Usage: node scripts/audit-wave3/copy-scan.mjs [file ...]
// Exit code 1 when a violation is found, 0 when only review items or
// nothing is found.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export function visibleText(html) {
  return String(html)
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&nbsp;/g, ' ')
    .replace(/\s+/g, ' ').trim();
}

const RULES = [
  { id: 'CP-41', kind: 'violation', label: 'dollar pricing',
    pattern: /\$\s?\d[\d,.]*\s*(?:\/|per\s+)?(?:month|mo\b|year|plan|subscription)|(?:price|plan|cost|pay|subscription)[^.]{0,40}\$\s?\d/gi },
  { id: 'CP-41', kind: 'review', label: 'dollar amount, confirm it is a prize value and not pricing',
    pattern: /\$\s?\d[\d,.]*k?\b/gi },
  { id: 'CP-42', kind: 'violation', label: 'rating claim with no named source in the same sentence',
    pattern: /\b\d(?:\.\d)?\s*(?:\/\s*5|stars?|star rating)\b(?![^.]{0,80}\b(?:trustpilot|google|app store|play store)\b)/gi },
  { id: 'CP-43', kind: 'violation', label: 'safe bet naming or a positive guarantee',
    pattern: /\bsafe bet\b|\bguaranteed (?:win|profit|returns?)\b|\brisk[-\s]?free bet\b/gi,
    negatedOk: true },
  { id: 'CP-44', kind: 'review', label: 'another sport named before football parity',
    pattern: /\b(?:tennis|basketball|ice hockey|baseball|american football|multi[-\s]?sport)\b/gi },
  { id: 'CP-45', kind: 'review', label: 'affiliate wording, confirm subscription stays the model and disclosure exists',
    pattern: /\baffiliate\b/gi },
  { id: 'CP-46', kind: 'violation', label: 'watermarked free slips as an upgrade lever',
    pattern: /\bwatermark(?:ed|s)?\b/gi },
  { id: 'CP-48', kind: 'review', label: 'bookmaker count claim, confirm every counted route is tested live',
    pattern: /\b\d+\+?\s*(?:bookmakers?|bookies)\b|\b(?:eight|nine|ten|twenty)\s+(?:conversion\s+)?(?:bookmakers?|bookies|routes)\b/gi },
];

function isNegated(text, index) {
  const before = text.slice(Math.max(0, index - 60), index).toLowerCase();
  return /\b(?:no|not|never|isn't|is not|no pick is a|nothing is a)\b[^.]*$/.test(before);
}

export function scanCopy(text, source = 'inline') {
  const findings = [];
  for (const rule of RULES) {
    for (const match of text.matchAll(rule.pattern)) {
      if (rule.negatedOk && isNegated(text, match.index)) continue;
      // A dollar amount already counted as pricing is not counted twice.
      if (rule.kind === 'review' && rule.id === 'CP-41' &&
          findings.some((f) => f.id === 'CP-41' && f.kind === 'violation' &&
            Math.abs(f.index - match.index) < 80)) continue;
      findings.push({ id: rule.id, kind: rule.kind, label: rule.label, source,
        index: match.index, excerpt: text.slice(Math.max(0, match.index - 60), match.index + 80) });
    }
  }
  // CP-47, copied rival plan names, credit prices or page copy, cannot be
  // proven by a pattern. It stays a named manual check in the report.
  return findings;
}

export function scanHtml(html, source) {
  return scanCopy(visibleText(html), source);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const files = process.argv.slice(2);
  const targets = files.length ? files : ['app/web-home/index.html'];
  let violations = 0;
  for (const file of targets) {
    const text = readFileSync(file, 'utf8');
    const findings = file.endsWith('.html') ? scanHtml(text, file) : scanCopy(text, file);
    for (const f of findings) {
      if (f.kind === 'violation') violations += 1;
      console.log(`${f.kind.toUpperCase()} ${f.id} ${f.source}: ${f.label}. Copy: ...${f.excerpt}...`);
    }
    console.log(`${file}: ${findings.filter((f) => f.kind === 'violation').length} violations, ` +
      `${findings.filter((f) => f.kind === 'review').length} review items. ` +
      'CP-47 rival copy is a manual check, not scanned.');
  }
  process.exitCode = violations ? 1 : 0;
}
