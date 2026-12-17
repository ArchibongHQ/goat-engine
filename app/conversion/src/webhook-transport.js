// Guarded outbound webhook transport (CP-40 egress guard).
//
// The dispatcher in webhooks.js signs and retries; this module owns the
// socket-facing checks a caller-supplied URL needs before any byte is
// sent: https on port 443 only, no credentials or fragment, no
// private, loopback, link-local, metadata or reserved destination,
// every DNS answer public, redirects never followed, one deadline
// covering lookup and send, and a reply stripped to status plus a
// numeric Retry-After. Errors are fixed strings: no url, host or
// upstream detail rides along.
//
// shortcut: DNS answers are checked, then the injected fetch resolves
// the name again, so a rebinding answer swapped between check and
// connect is not pinned here. Upgrade path: live wiring injects a
// fetch whose dispatcher pins the checked addresses (undici Agent
// connect lookup) and proves it against a rebinding fixture before
// live delivery is claimed. Until then this is a pre-flight guard,
// not proof of live egress.
import { isIP } from 'node:net';
import { lookup as dnsLookup } from 'node:dns/promises';

const MAX_BODY_BYTES = 64 * 1024;
const ALLOWED_HEADERS = new Set([
  'content-type', 'webhook-id', 'webhook-timestamp', 'webhook-signature',
]);

// Non-public IPv4 blocks, fail closed: loopback, private, CGNAT,
// link-local (cloud metadata lives there), documentation, benchmark,
// multicast and reserved space.
const V4_BLOCKED = [
  ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10],
  ['127.0.0.0', 8], ['169.254.0.0', 16], ['172.16.0.0', 12],
  ['192.0.0.0', 24], ['192.0.2.0', 24], ['192.88.99.0', 24],
  ['192.168.0.0', 16], ['198.18.0.0', 15], ['198.51.100.0', 24],
  ['203.0.113.0', 24], ['224.0.0.0', 4], ['240.0.0.0', 4],
];

function v4ToInt(address) {
  return address.split('.').reduce((n, part) => (n << 8) + Number(part), 0) >>> 0;
}

function isPublicV4(address) {
  const value = v4ToInt(address);
  return !V4_BLOCKED.some(([base, prefix]) => {
    const mask = prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
    return (value & mask) === (v4ToInt(base) & mask);
  });
}

// Expand an IPv6 literal to eight 16-bit groups, or null if malformed.
// An embedded dotted quad counts as the last two groups.
function v6Groups(address) {
  let text = address.toLowerCase();
  const zone = text.indexOf('%');
  if (zone !== -1) return null; // zone ids name a local interface
  const quad = text.match(/(\d+\.\d+\.\d+\.\d+)$/);
  if (quad) {
    if (isIP(quad[1]) !== 4) return null;
    const n = v4ToInt(quad[1]);
    text = `${text.slice(0, quad.index)}${(n >>> 16).toString(16)}:${(n & 0xffff).toString(16)}`;
  }
  const halves = text.split('::');
  if (halves.length > 2) return null;
  const side = (s) => (s === '' ? [] : s.split(':').map((g) => parseInt(g, 16)));
  const head = side(halves[0]);
  const tail = halves.length === 2 ? side(halves[1]) : null;
  const groups = tail === null
    ? head
    : [...head, ...Array(8 - head.length - tail.length).fill(0), ...tail];
  if (groups.length !== 8
    || groups.some((g) => !Number.isInteger(g) || g < 0 || g > 0xffff)) {
    return null;
  }
  return groups;
}

function isPublicV6(address) {
  const g = v6Groups(address);
  if (!g) return false;
  // v4-mapped ::ffff:a.b.c.d is judged by the embedded address.
  if (g.slice(0, 5).every((x) => x === 0) && g[5] === 0xffff) {
    return isPublicV4(`${g[6] >> 8}.${g[6] & 0xff}.${g[7] >> 8}.${g[7] & 0xff}`);
  }
  // Public space today is global unicast 2000::/3. That alone refuses
  // loopback, unique-local, link-local, multicast, NAT64 and discard.
  if ((g[0] & 0xe000) !== 0x2000) return false;
  if (g[0] === 0x2001 && g[1] < 0x0200) return false; // 2001::/23 special
  if (g[0] === 0x2001 && g[1] === 0x0db8) return false; // documentation
  if (g[0] === 0x2002) return false; // 6to4 embeds an unchecked v4
  if (g[0] === 0x3fff && (g[1] & 0xf000) === 0) return false; // 3fff::/20 documentation
  return true;
}

export function isPublicIp(address) {
  const family = isIP(address);
  if (family === 4) return isPublicV4(address);
  if (family === 6) return isPublicV6(address);
  return false;
}

const INTERNAL_SUFFIXES = [
  '.localhost', '.local', '.internal', '.home.arpa', '.invalid',
  '.test', '.example', '.onion',
];

// Synchronous half of the guard: everything decidable from the URL
// text alone. The transport adds the DNS answer check on top.
export function assertPublicHttpsUrl(url) {
  let parsed;
  try { parsed = new URL(url); } catch {
    throw new Error('webhook url must be a valid https url');
  }
  if (parsed.protocol !== 'https:') {
    throw new Error('webhook url must be https');
  }
  if (parsed.username || parsed.password) {
    throw new Error('webhook url must not carry credentials');
  }
  if (parsed.hash) throw new Error('webhook url must not carry a fragment');
  if (parsed.port && parsed.port !== '443') {
    throw new Error('webhook url must use port 443');
  }
  const host = parsed.hostname.toLowerCase().replace(/\.$/, '');
  const literal = host.startsWith('[') ? host.slice(1, -1) : host;
  if (isIP(literal)) {
    if (!isPublicIp(literal)) {
      throw new Error('webhook url must use a public destination');
    }
    return parsed.toString();
  }
  if (!host.includes('.') || host.includes('_') || host === 'localhost'
    || INTERNAL_SUFFIXES.some((suffix) => host.endsWith(suffix))) {
    throw new Error('webhook url must use a public destination');
  }
  return parsed.toString();
}

async function defaultLookup(hostname) {
  return dnsLookup(hostname, { all: true, verbatim: true });
}

function retryAfterOf(headers) {
  const raw = typeof headers?.get === 'function'
    ? headers.get('retry-after')
    : headers?.['retry-after'];
  const text = raw == null ? '' : String(raw).trim();
  return /^\d{1,6}$/.test(text) ? text : null;
}

export function createGuardedWebhookTransport({
  fetchImpl = globalThis.fetch,
  lookup = defaultLookup,
  timeoutMs = 5000,
} = {}) {
  if (typeof fetchImpl !== 'function') {
    throw new Error('webhook transport needs a fetch implementation');
  }
  if (typeof lookup !== 'function') {
    throw new Error('webhook transport needs a lookup function');
  }
  if (!Number.isInteger(timeoutMs) || timeoutMs < 10 || timeoutMs > 30_000) {
    throw new Error('webhook transport timeoutMs must be 10 to 30000');
  }

  return async function send({ url, method, headers = {}, body } = {}) {
    const target = assertPublicHttpsUrl(url);
    if (method !== 'POST') throw new Error('webhook transport only sends POST');
    if (typeof body !== 'string' || Buffer.byteLength(body) > MAX_BODY_BYTES) {
      throw new Error('webhook payload too large');
    }
    const cleanHeaders = {};
    for (const [name, value] of Object.entries(headers)) {
      const key = name.toLowerCase();
      if (!ALLOWED_HEADERS.has(key) || typeof value !== 'string'
        || /[\r\n]/.test(value)) {
        throw new Error('webhook transport refuses that header');
      }
      cleanHeaders[key] = value;
    }

    const host = new URL(target).hostname.replace(/^\[|\]$/g, '');
    const controller = new AbortController();
    let timer;
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => {
        controller.abort();
        reject(new Error('webhook transport timed out'));
      }, timeoutMs);
    });
    const work = (async () => {
      if (!isIP(host)) {
        let answers;
        try {
          answers = await lookup(host.replace(/\.$/, ''));
        } catch {
          throw new Error('webhook destination could not be verified');
        }
        const addresses = (Array.isArray(answers) ? answers : [])
          .map((a) => (typeof a === 'string' ? a : a?.address));
        // One private answer among public ones still fails: the
        // resolver may hand the socket any of them.
        if (addresses.length === 0
          || addresses.some((a) => !isPublicIp(a))) {
          throw new Error('webhook destination could not be verified');
        }
      }
      let response;
      try {
        response = await fetchImpl(target, {
          method: 'POST',
          headers: cleanHeaders,
          body,
          redirect: 'manual', // a 3xx is an answer, never a new target
          signal: controller.signal,
        });
      } catch {
        if (controller.signal.aborted) {
          throw new Error('webhook transport timed out');
        }
        throw new Error('webhook transport failed');
      }
      const status = response?.status;
      if (!Number.isInteger(status) || status < 100 || status > 599) {
        throw new Error('webhook transport returned no usable status');
      }
      // The body is never read; release the socket where we can.
      try { await response.body?.cancel?.(); } catch { /* already closed */ }
      const retryAfter = retryAfterOf(response.headers);
      return {
        status,
        headers: retryAfter ? { 'retry-after': retryAfter } : {},
      };
    })();
    work.catch(() => {}); // a deadline loser must not crash the process
    try {
      return await Promise.race([work, deadline]);
    } finally {
      clearTimeout(timer);
    }
  };
}
