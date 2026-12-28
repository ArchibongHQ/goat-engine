// Resend DNS record checker, lane 4592, lane 4584 slice B.
// One owner for comparing the expected SPF, DKIM and DMARC record set with
// a public DNS readback, so no caller reads published as verified. Pure
// comparison only: no lookup, no credential, no network, no send path.
// The caller supplies expected records copied from the provider dashboard
// and actual records read back from public DNS with resolver and read time.

const KINDS = ['spf', 'dkim', 'dmarc'];

function normHost(host) {
  return typeof host === 'string' ? host.trim().toLowerCase().replace(/\.$/, '') : '';
}

function normType(type) {
  return typeof type === 'string' ? type.trim().toUpperCase() : '';
}

// Value case is preserved because a DKIM public key is case sensitive.
// Only presentation noise is removed: outer quotes and repeated spaces.
function normValue(value) {
  if (typeof value !== 'string') return '';
  let v = value.trim();
  if (v.length > 1 && v.startsWith('"') && v.endsWith('"')) v = v.slice(1, -1);
  return v.replace(/\s+/g, ' ').trim();
}

function shapeOk(kind, host, value) {
  if (!host || !value) return 'expected_value_shape';
  if (kind === 'dmarc' && !host.startsWith('_dmarc.')) return 'expected_host_shape';
  if (kind === 'dkim' && !host.includes('_domainkey')) return 'expected_host_shape';
  if (kind === 'spf' && !/^v=spf1(\s|$)/i.test(value)) return 'expected_value_shape';
  if (kind === 'dmarc' && !/^v=DMARC1(\s|;|$)/i.test(value)) return 'expected_value_shape';
  if (kind === 'dkim' && !(/v=DKIM1/i.test(value) || /(^|;)\s*p=/.test(value))) {
    return 'expected_value_shape';
  }
  return null;
}

function fail(reason) {
  return { ok: false, reason, records: [], readAt: null };
}

/**
 * Compare expected DNS records with a public readback.
 * Inputs: expected array of kind, host, type and value for spf, dkim and
 * dmarc exactly once each; readback with resolver name, readAt date and
 * actual records of host, type and value; now for the future date check.
 * Output: ok true only when every expected record matches exactly and the
 * readback is dated, per-record status match, missing, mismatch or
 * unexpected named by host, and a named reason otherwise. Never throws.
 */
export function checkDnsRecords(expected, readback, now = new Date()) {
  if (!Array.isArray(expected)) return fail('expected_records_invalid');
  const seen = new Set();
  const wanted = [];
  for (const row of expected) {
    const kind = row && typeof row.kind === 'string' ? row.kind.trim().toLowerCase() : '';
    if (!KINDS.includes(kind)) return fail('expected_kind_unknown');
    if (seen.has(kind)) return fail('expected_kind_duplicate');
    seen.add(kind);
    const host = normHost(row.host);
    const type = normType(row.type) || 'TXT';
    const value = normValue(row.value);
    const shape = shapeOk(kind, host, value);
    if (shape) return fail(shape);
    wanted.push({ kind, host, type, value });
  }
  if (KINDS.some((kind) => !seen.has(kind))) return fail('expected_kind_missing');

  if (!readback || typeof readback !== 'object') return fail('readback_invalid');
  if (typeof readback.resolver !== 'string' || !readback.resolver.trim()) {
    return fail('readback_resolver_missing');
  }
  const readAt = typeof readback.readAt === 'string' ? readback.readAt : '';
  const when = new Date(readAt);
  if (!readAt || Number.isNaN(when.getTime())) return fail('readback_date_invalid');
  const nowMs = now instanceof Date && !Number.isNaN(now.getTime()) ? now.getTime() : Date.now();
  if (when.getTime() > nowMs) return fail('readback_date_future');
  if (!Array.isArray(readback.records)) return fail('readback_records_invalid');

  const actual = readback.records
    .filter((row) => row && typeof row === 'object')
    .map((row) => ({ host: normHost(row.host), type: normType(row.type) || 'TXT', value: normValue(row.value) }));

  const records = wanted.map((want) => {
    const atHost = actual.filter((row) => row.host === want.host && row.type === want.type);
    let status = 'missing';
    if (atHost.some((row) => row.value === want.value)) {
      // A second different value at the same host and type breaks SPF or
      // DMARC authentication, so an exact match beside it still fails.
      status = atHost.some((row) => row.value !== want.value) ? 'unexpected' : 'match';
    } else if (atHost.length) {
      status = 'mismatch';
    }
    return { kind: want.kind, host: want.host, type: want.type, status };
  });

  const ok = records.every((row) => row.status === 'match');
  return { ok, reason: ok ? null : 'dns_readback_mismatch', records, readAt };
}
