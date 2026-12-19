// Live logged-out transports learned 19 Dec 2026 from public bundles
// and browser captures. No login, no stake, no bypass. A block or
// 429 is a hard stop: callers must not retry around it.
const HOSTS = {
  msport: 'https://www.msport.com',
  football: 'https://www.football.com',
  bangbet: 'https://bet-api.bangbet.com',
};
const HEADERS = {
  msport: { Accept: 'application/json', operId: '2', Platform: 'wap',
    ClientId: 'wap', Referer: 'https://www.msport.com/ng/',
    Origin: 'https://www.msport.com' },
  football: { Accept: 'application/json', OperId: '8', Platform: 'wap',
    ClientId: 'wap', Referer: 'https://www.football.com/ng/' },
  bangbet: { Accept: 'application/json',
    Referer: 'https://www.bangbet.com/ng/',
    Origin: 'https://www.bangbet.com' },
};
async function call(fetchImpl, url, init, book) {
  const res = await fetchImpl(url, { ...init,
    signal: AbortSignal.timeout(20000) });
  if (res.status === 403 || res.status === 429) {
    throw new Error(`${book} blocked HTTP ${res.status}; stop, do not retry around it`);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || body == null) throw new Error(`${book} call failed HTTP ${res.status}`);
  return body;
}
// Shape matches createSportradarAdapter transport: create/load(book,path,...)
export function createFamilyTransport({ fetchImpl = fetch } = {}) {
  if (typeof fetchImpl !== 'function') throw new Error('fetchImpl required');
  return Object.freeze({
    async create(book, path, payload) {
      if (!HOSTS[book]) {
        throw new Error(`no live create transport for ${book}`);
      }
      // Football.com create shape is bundle evidence only (19 Dec
      // 2026 full closure): POST /api/ng/orders/share with OperId
      // 8, Platform wap, ClientId wap. The transport allows that
      // one path so a logged-out live proof can run when the API
      // is reachable. The live API returned a CloudFront 403 from
      // this machine and that block is a hard stop, so no live
      // create and no 20 of 20 exact reload exist yet. The
      // adapter keeps canCreate false and refuses create until
      // that proof passes; allowing the path here proves nothing.
      if (book === 'football' && path !== '/api/ng/orders/share') {
        throw new Error('no live create transport for football except /api/ng/orders/share');
      }
      return call(fetchImpl, HOSTS[book] + path, { method: 'POST',
        headers: { ...HEADERS[book], 'Content-Type': 'application/json' },
        body: JSON.stringify(payload) }, book);
    },
    async load(book, path, code) {
      if (!HOSTS[book]) throw new Error(`no live load transport for ${book}`);
      if (book === 'bangbet') {
        return call(fetchImpl, HOSTS[book] + path, { method: 'POST',
          headers: { ...HEADERS[book],
            'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8' },
          body: new URLSearchParams({ bookingCode: code }) }, book);
      }
      return call(fetchImpl, HOSTS[book] + path,
        { method: 'GET', headers: HEADERS[book] }, book);
    },
  });
}
// BetKing (Cloudflare challenge) and Bet9ja (Akamai 403) block curl,
// rechecked 19 Dec 2026. Browser codes RN1VRC, 66BCFRL and 66BDRFN
// prove the UI route only, exact 2 of 2 each; Bet9ja page fields
// txtPrenotatore, txtImporto and txtCodiceCoupon are recorded, but
// endpoint shapes were not captured, so refuse. No bypass.
export function createBet9jaTransport() {
  throw new Error('Bet9ja transport not captured yet: Akamai blocks curl, '
    + 'logged-out create and load requests must come from a browser capture');
}
