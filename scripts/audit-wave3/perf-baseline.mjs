// PERF-001 to PERF-010 baseline measurement. This script measures and
// reports only. It changes no page, query, cache, image or interface
// behaviour, because the final performance pass is held last after
// functional closeout. Run it again in that pass and compare the two
// JSON files with --compare to get before and after numbers.
// Usage:
//   node scripts/audit-wave3/perf-baseline.mjs > baseline.json
//   node scripts/audit-wave3/perf-baseline.mjs --compare baseline.json
import { existsSync, readFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { fileURLToPath } from 'node:url';

const read = (path) => (existsSync(path) ? readFileSync(path, 'utf8') : '');
const bytes = (path) => (existsSync(path) ? readFileSync(path).length : null);
const count = (text, pattern) => (text.match(pattern) || []).length;

// Count only the names under the top level services key. A plain
// two-space indent count also catches volume names, which inflated
// the first baseline from one service to two.
export function countComposeServices(compose) {
  let inServices = false;
  let services = 0;
  for (const line of String(compose).split(/\r?\n/)) {
    if (/^services:\s*$/.test(line)) { inServices = true; continue; }
    if (/^[A-Za-z][\w-]*:/.test(line)) inServices = false;
    if (inServices && /^ {2}[a-z][\w-]*:\s*$/.test(line)) services += 1;
  }
  return services;
}

function surface(path) {
  const text = read(path);
  const images = text.match(/<img\b[^>]*>/gi) || [];
  return {
    path,
    bytes: bytes(path),
    gzipBytes: text ? gzipSync(text).length : null,
    inlineStyleChars: [...text.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)]
      .reduce((sum, m) => sum + m[1].length, 0),
    inlineScriptChars: [...text.matchAll(/<script\b(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)]
      .reduce((sum, m) => sum + m[1].length, 0),
    base64Chars: [...text.matchAll(/data:[^;]+;base64,([A-Za-z0-9+/=]+)/g)]
      .reduce((sum, m) => sum + m[1].length, 0),
    fontFamilies: [...new Set([...text.matchAll(/family=([^&"':]+)/g)].map((m) => m[1]))],
    images: images.length,
    imagesWithoutDimensions: images.filter((tag) => !/\bwidth=/.test(tag) || !/\bheight=/.test(tag)).length,
    dataUriImages: images.filter((tag) => /src="data:/.test(tag)).length,
  };
}

export function perfBaseline(root = '.') {
  const at = (path) => (root === '.' ? path : `${root}/${path}`);
  const home = surface(at('app/web-home/index.html'));
  const subscriber = surface(at('app/public-app/index.html'));
  const admin = surface(at('app/admin-ui/index.html'));
  const publicServer = read(at('app/public-app/server.mjs'));
  const collection = read(at('app/db/src/collection-store.mjs'));
  const localServices = read(at('app/public-app/local-services.mjs'));
  const neon = read(at('app/db/src/neon-client.mjs'));
  const rls = read(at('app/db/src/rls.mjs'));
  const dockerfile = read(at('deploy/Dockerfile'));
  const compose = read(at('deploy/docker-compose.coolify.yml'));
  const loopFiles = ['app/public-app/tracking-alerts.mjs',
    'app/admin-ui/paperclip-dispatch.mjs', 'app/payments/payments.mjs'];
  const held = 'Fix held for the final performance pass after functional closeout.';
  return {
    measuredAt: new Date().toISOString(),
    measuredAtWat: new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos',
      dateStyle: 'medium', timeStyle: 'medium' }).format(new Date()) + ' WAT',
    note: 'Measured from files and code patterns in this checkout. No live timing, no load test, no field data.',
    'PERF-001': { measured: home, blocked: ['Lab vitals need a browser harness and a device profile.'], held },
    'PERF-002': {
      measured: {
        subscriberShellBytes: (subscriber.bytes || 0) + (bytes(at('app/public-app/app.js')) || 0),
        appJsBytes: bytes(at('app/public-app/app.js')),
        cacheControlMentionsInServer: count(publicServer, /cache-control/gi),
        etagMentionsInServer: count(publicServer, /etag/gi),
        gzipMentionsInServer: count(publicServer, /gzip|content-encoding/gi),
        serviceWorkerCacheNames: [...new Set(read(at('app/public-app/refill2.mjs'))
          .match(/defter-shell-v\d+/g) || [])],
      },
      blocked: ['Served headers need a deployed address.'], held },
    'PERF-003': {
      measured: {
        collectionStoreBytes: bytes(at('app/db/src/collection-store.mjs')),
        selectMentions: count(collection, /\bselect\b/gi),
        limitMentions: count(collection, /\blimit\b/gi),
        wholeFileReadMentions: count(localServices, /readFileSync/g),
        wholeFileWriteMentions: count(localServices, /writeFileSync/g),
        renameMentions: count(localServices, /renameSync/g),
      },
      blocked: ['Row counts and query plans need staging data at one, ten, one hundred and one thousand rows.'], held },
    'PERF-004': {
      measured: {
        neonClientBytes: bytes(at('app/db/src/neon-client.mjs')),
        timeoutMentions: count(neon, /timeout/gi),
        rlsBytes: bytes(at('app/db/src/rls.mjs')),
        rlsStatementMentions: count(rls, /\b(?:set|select|begin|commit)\b/gi),
        queryCounterWiredInApp: /query-counter|createQueryCounter/.test(publicServer + neon),
      },
      blocked: ['Call count per route needs the counter wired in the final pass. Harness is ready in scripts/audit-wave3/query-counter.mjs.'], held },
    'PERF-005': {
      measured: { admin, noStoreMentionsInAdminServer: count(read(at('app/admin-ui/server.mjs')), /no-store/gi) },
      blocked: ['Board report size and phone scroll cost need one large board day sample and a device.'], held },
    'PERF-006': {
      measured: {
        homeImages: home.images, homeImagesWithoutDimensions: home.imagesWithoutDimensions,
        homeDataUriImages: home.dataUriImages,
        subscriberImages: subscriber.images,
        subscriberImagesWithoutDimensions: subscriber.imagesWithoutDimensions,
      },
      blocked: ['Layout shift score needs the lab harness.'], held },
    'PERF-007': {
      measured: {
        note: 'Merged into UX-007 in the register. Measured here so the range is complete.',
        robotsMetaOnHome: /name="robots"/.test(read(at('app/web-home/index.html'))),
        canonicalOnHome: /rel="canonical"/.test(read(at('app/web-home/index.html'))),
        robotsFileExists: existsSync(at('app/web-home/robots.txt')) || existsSync(at('robots.txt')),
        sitemapExists: existsSync(at('app/web-home/sitemap.xml')) || existsSync(at('sitemap.xml')),
        noindexOnSubscriber: /noindex/.test(read(at('app/public-app/index.html'))),
        noindexOnAdmin: /noindex/.test(read(at('app/admin-ui/index.html'))),
      },
      blocked: ['Canonical address per audience is an owner decision.'], held },
    'PERF-008': {
      measured: Object.fromEntries(loopFiles.map((path) => [path, {
        bytes: bytes(at(path)),
        awaitMentions: count(read(at(path)), /\bawait\b/g),
        forLoopMentions: count(read(at(path)), /\bfor\s*\(/g),
      }])),
      blocked: ['Outside call count and timing per job need the counter plus provider rate limit facts.'], held },
    'PERF-009': {
      measured: {
        clarityTagBytes: bytes(at('app/public-app/clarity-tag.mjs')),
        dynamicScriptCreationInAppJs: count(read(at('app/public-app/app.js')), /createElement\(['"]script['"]\)/g),
        clerkMentionsInAppJs: count(read(at('app/public-app/app.js')), /clerk/gi),
        clarityMentionsInAppJs: count(read(at('app/public-app/app.js')), /clarity/gi),
      },
      blocked: ['Third party script weight needs a live browser run in each consent state.'], held },
    'PERF-010': {
      measured: {
        dockerfileCopiesWholeApp: /^COPY app /m.test(dockerfile),
        composeServices: countComposeServices(compose),
        replicasMentions: count(compose, /replicas/g),
        resourceLimitMentions: count(compose, /cpus|mem_limit|deploy:/g),
        healthcheckPresent: /HEALTHCHECK/.test(dockerfile),
      },
      blocked: ['Cold start time, image size and capacity need the chosen host and owner scale numbers. No load test was run.'], held },
  };
}

export function compareBaseline(before, after) {
  const rows = [];
  const walk = (path, a, b) => {
    if (typeof a === 'number' && typeof b === 'number') {
      rows.push({ path, before: a, after: b, delta: b - a,
        percent: a === 0 ? null : Math.round(((b - a) / a) * 1000) / 10 });
    } else if (a && b && typeof a === 'object' && typeof b === 'object') {
      for (const key of Object.keys(a)) walk(path ? `${path}.${key}` : key, a[key], b[key]);
    }
  };
  walk('', before, after);
  return rows.filter((row) => row.delta !== 0);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const after = perfBaseline('.');
  const compareAt = process.argv.indexOf('--compare');
  if (compareAt >= 0) {
    const before = JSON.parse(readFileSync(process.argv[compareAt + 1], 'utf8'));
    const rows = compareBaseline(before, after);
    if (!rows.length) console.log('No measured number changed.');
    for (const row of rows) {
      console.log(`${row.path}: ${row.before} to ${row.after} (${row.delta >= 0 ? '+' : ''}${row.delta}` +
        `${row.percent === null ? '' : `, ${row.percent}%`})`);
    }
  } else {
    console.log(JSON.stringify(after, null, 2));
  }
}
