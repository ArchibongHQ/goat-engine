// Phone-ready proof without a phone: health, viewport, page weight.
// Usage: BASE_URL=http://127.0.0.1:8788 node deploy/phone-ready-check.mjs
const base = process.env.BASE_URL || 'http://127.0.0.1:8788';
const health = await fetch(`${base}/health`).then(r => r.json());
if (!health.ok) throw new Error('health not ok');
const html = await fetch(base).then(r => r.text());
const checks = {
  health_ok: health.ok === true,
  viewport: /name="viewport"[^>]*width=device-width/.test(html),
  charset: /charset="?utf-8/i.test(html),
  under_500kb: Buffer.byteLength(html) < 500_000,
  bytes: Buffer.byteLength(html),
};
console.log(JSON.stringify(checks));
if (!checks.viewport || !checks.charset || !checks.under_500kb) process.exit(1);
