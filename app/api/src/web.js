// Web adapter: framework-free request -> {statusCode, body}.
// Mount in Next route handlers later; no live server here.
export function handleWebRequest(api, { method, path, auth } = {}) {
  if (method !== 'GET') return { statusCode: 405, body: { error: 'method_not_allowed' } };
  const fixture = /^\/api\/fixture\/([^/]+)$/.exec(path || '');
  const result = path === '/api/today' ? api.today(auth)
    : path === '/api/slips' ? api.slips(auth)
    : fixture ? api.fixture(auth, decodeURIComponent(fixture[1]))
    : null;
  if (!result) return { statusCode: 404, body: { error: 'not_found' } };
  if (result.error === 'unauthorised') return { statusCode: 401, body: { error: 'unauthorised' } };
  if (result.error) return { statusCode: 503, body: { error: 'analysis_unavailable' } };
  if (result.status === 'not_in_catalogue') return { statusCode: 404, body: result };
  return { statusCode: 200, body: result };
}
