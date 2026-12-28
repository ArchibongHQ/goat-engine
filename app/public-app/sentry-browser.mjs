// Sentry browser capture, dark until a caller wires it.
//
// Lane 4471 bound browser capture as its own slice because browser
// events can carry page addresses and user agent detail. This module
// therefore sends the smallest useful event: error type, redacted
// bounded message, stack file basename and line only, route path
// without query or fragment, environment, and release. It never
// reads cookies, storage, form fields, user agent, or breadcrumbs,
// and it installs no listener until a caller passes an explicit
// enabled flag with a valid public DSN. Caller wiring, the privacy
// wording, and the project choice stay Peter gates at the slot.
//
// No dependency is added. The hand written envelope matches the
// server capture route already proven for ingest.

const INSTALLED = Symbol.for('goat.sentryBrowserCapture');
const MESSAGE_CAP = 1000;
const FRAME_CAP = 20;
const ROUTE_CAP = 200;

function redact(text) {
  return String(text ?? '')
    .replace(/\b(password|passcode|passwd|pwd|pin|otp|secret|api[ -]?key|token)\b\s*(?:is|:|=)\s*\S+/gi, '[redacted]')
    .replace(/\bBearer\s+[A-Za-z0-9._~+/-]+=*/g, '[redacted]')
    .replace(/\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9_-]+/g, '[redacted]')
    .replace(/\bwhsec_[A-Za-z0-9+/=_-]+/g, '[redacted]')
    .replace(/[^\s@]+@[^\s@]+/g, '[redacted]')
    .replace(/([?&][^=\s&]+)=[^&\s)]+/g, '$1=[redacted]')
    .replace(/\+?\d(?:[\s().-]*\d)+/g, (m) => (m.replace(/\D/g, '').length >= 9 ? '[redacted]' : m))
    .replace(/\b\d{9,}\b/g, '[redacted]');
}

function bounded(text, cap) {
  const clean = redact(text);
  return clean.length > cap ? `${clean.slice(0, cap)} [truncated]` : clean;
}

function routePath(route) {
  let path = '/';
  try {
    path = new URL(String(route || '/'), 'https://route.invalid').pathname || '/';
  } catch {
    path = '/';
  }
  return bounded(path, ROUTE_CAP);
}

function stackFrames(error) {
  const lines = String(error?.stack || '').split('\n').slice(1, FRAME_CAP + 1);
  const frames = [];
  for (const line of lines) {
    const match = line.match(/([^/\s()?:]+\.[A-Za-z0-9]+)(?:\?[^:\s()]*)?:(\d+)(?::\d+)?\)?\s*$/);
    if (match) frames.push(`${bounded(match[1], 120)}:${match[2]}`);
  }
  return frames;
}

function defaultEventId() {
  const bytes = new Uint8Array(16);
  globalThis.crypto?.getRandomValues?.(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
}

// Parse a public browser DSN. Input is the DSN string a caller got
// from public configuration. Output is the envelope address plus
// project id, or null for anything that is not an https Sentry
// ingest host with a plain public key and numeric project. A
// password part, port, query, fragment, or lookalike host refuses,
// so error context can never be posted to the wrong place.
export function parseBrowserDsn(dsn) {
  let url;
  try { url = new URL(String(dsn || '')); } catch { return null; }
  if (url.protocol !== 'https:' || url.password || url.port || url.search || url.hash) return null;
  if (!/^[A-Fa-f0-9]{32}$/.test(url.username)) return null;
  if (!/^o\d+\.ingest(?:\.[a-z]{2})?\.sentry\.io$/.test(url.hostname)) return null;
  const projectId = url.pathname.replace(/^\//, '');
  if (!/^\d+$/.test(projectId)) return null;
  const envelopeUrl = `https://${url.hostname}/api/${projectId}/envelope/`
    + `?sentry_version=7&sentry_key=${url.username}`;
  return { envelopeUrl, projectId, publicKey: url.username };
}

// Build one redacted browser event. Inputs are the error, route,
// environment, release, clock, and event id, all caller supplied so
// tests stay offline and deterministic. Output is the Sentry event
// object. It never throws on hostile error shapes.
export function buildBrowserEvent({
  error, route = '/', environment = 'production', release = 'release_absent',
  now = () => new Date(), eventId,
} = {}) {
  const type = bounded(error?.name || 'Error', 120) || 'Error';
  const message = bounded(error?.message || error || 'browser error', MESSAGE_CAP);
  const frames = stackFrames(error);
  return {
    event_id: /^[A-Fa-f0-9]{32}$/.test(eventId || '') ? eventId : defaultEventId(),
    timestamp: now().toISOString(),
    platform: 'javascript',
    level: 'error',
    environment: bounded(environment, 60) || 'production',
    release: bounded(release, 120) || 'release_absent',
    logger: 'browser',
    tags: { route: routePath(route), source: 'browser' },
    exception: {
      values: [{
        type,
        value: message,
        ...(frames.length ? { stacktrace: { frames: frames.map((frame) => ({ filename: frame })) } } : {}),
      }],
    },
    extra: { frames },
  };
}

// Install browser capture on one window. Inputs are the window, DSN,
// explicit enabled flag, injected fetch, environment, release, and
// the per page storm cap. Output is a handle with capture and
// uninstall, or a named refusal with zero listeners installed.
// Capture never throws into the page and makes one attempt only.
export function installSentryBrowserCapture({
  window: win, dsn, enabled = false, fetchImpl = globalThis.fetch,
  environment = 'production', release = 'release_absent', maxEvents = 5,
  now = () => new Date(),
} = {}) {
  if (enabled !== true) return { ok: false, reason: 'browser_capture_not_enabled' };
  const parsed = parseBrowserDsn(dsn);
  if (!parsed) return { ok: false, reason: 'sentry_dsn_invalid' };
  if (!win?.addEventListener || !win?.removeEventListener) {
    return { ok: false, reason: 'window_unavailable' };
  }
  if (win[INSTALLED]) return { ok: false, reason: 'browser_capture_already_installed' };
  if (typeof fetchImpl !== 'function') return { ok: false, reason: 'fetch_unavailable' };

  const cap = Number.isSafeInteger(maxEvents) && maxEvents > 0 ? maxEvents : 5;
  let sent = 0;

  async function capture(error) {
    if (sent >= cap) return { captured: false, reason: 'browser_capture_storm_cap' };
    sent += 1;
    const event = buildBrowserEvent({
      error, route: win.location?.pathname || '/', environment, release, now,
    });
    const payload = JSON.stringify(event);
    const body = [
      JSON.stringify({ event_id: event.event_id, sent_at: event.timestamp }),
      JSON.stringify({ type: 'event', length: payload.length }),
      payload,
    ].join('\n');
    try {
      const res = await fetchImpl(parsed.envelopeUrl, {
        method: 'POST',
        headers: { 'content-type': 'application/x-sentry-envelope' },
        body,
        credentials: 'omit',
        keepalive: true,
        ...(globalThis.AbortSignal?.timeout ? { signal: AbortSignal.timeout(5000) } : {}),
      });
      if (!res?.ok) return { captured: false, reason: 'vendor_unavailable', status: res?.status ?? null };
      const data = await res.json?.().catch(() => ({}));
      return { captured: true, eventId: data?.id || event.event_id };
    } catch {
      return { captured: false, reason: 'vendor_unavailable' };
    }
  }

  const onError = (event) => capture(event?.error || event?.message || 'browser error');
  const onRejection = (event) => capture(event?.reason || 'unhandled rejection');
  win.addEventListener('error', onError);
  win.addEventListener('unhandledrejection', onRejection);
  win[INSTALLED] = true;

  return {
    ok: true,
    capture,
    sentCount: () => sent,
    uninstall() {
      win.removeEventListener('error', onError);
      win.removeEventListener('unhandledrejection', onRejection);
      delete win[INSTALLED];
    },
  };
}
