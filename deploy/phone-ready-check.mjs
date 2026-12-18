// Phone-ready proof without a phone: health, viewport, page weight.
// Usage: BASE_URL=http://127.0.0.1:8788 node deploy/phone-ready-check.mjs
// Fails closed: only a direct 200 health answer with ok true and a
// direct 200 HTML page count. Redirects, error pages carrying the
// right meta tags, a credential in the base URL and a hung server
// all fail, and the base URL is never echoed back.
const fail = (why) => { console.error(`phone-ready: ${why}`); process.exit(1); };

let base;
try {
  base = new URL(process.env.BASE_URL || 'http://127.0.0.1:8788');
} catch { fail('BASE_URL is not a valid URL'); }
if (!['http:', 'https:'].includes(base.protocol)) fail('BASE_URL must be http or https');
if (base.username || base.password) fail('BASE_URL must not carry a credential');
if (base.search || base.hash) fail('BASE_URL must not carry a query or fragment');
const origin = `${base.origin}${base.pathname.replace(/\/+$/, '')}`;

const timeoutMs = Number(process.env.PHONE_READY_TIMEOUT_MS || 10000);
if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) fail('PHONE_READY_TIMEOUT_MS must be positive');

async function get(path) {
  let res;
  try {
    res = await fetch(`${origin}${path}`, {
      redirect: 'manual',
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch { fail(`${path || '/'} did not answer in time`); }
  if (res.status !== 200) fail(`${path || '/'} answered ${res.status}, not 200`);
  return res;
}

const healthRes = await get('/health');
if (!/application\/json/.test(healthRes.headers.get('content-type') || '')) {
  fail('/health did not answer JSON');
}
const health = await healthRes.json().catch(() => null);
if (!health || health.ok !== true) fail('health not ok');

const pageRes = await get('/');
if (!/text\/html/.test(pageRes.headers.get('content-type') || '')) {
  fail('home page did not answer HTML');
}
const html = await pageRes.text();
const meta = (name) => {
  const tag = html.match(new RegExp(`<meta\\b[^>]*\\bname=["']${name}["'][^>]*>`, 'i'))?.[0]
    || html.match(new RegExp(`<meta\\b[^>]*\\bcontent=["'][^"']*["'][^>]*\\bname=["']${name}["'][^>]*>`, 'i'))?.[0]
    || '';
  return tag.match(/\bcontent=["']([^"']*)["']/i)?.[1] || '';
};
const checks = {
  health_ok: true,
  viewport: /width=device-width/.test(meta('viewport')),
  charset: /<meta\b[^>]*\bcharset=["']?utf-8\b/i.test(html),
  under_500kb: Buffer.byteLength(html) < 500_000,
  bytes: Buffer.byteLength(html),
};
console.log(JSON.stringify(checks));
if (!checks.viewport || !checks.charset || !checks.under_500kb) process.exit(1);
