// CP-30 developer SDK and MCP, offline local slice over the CP-35
// public API. Not published and not sellable yet: CP-35 keys and
// idempotency records live in local memory until durable deploy
// storage lands, and live proof with an outside caller is owed.
// The key travels in the x-api-key header from a backend only,
// never in a URL. Convert always sends an idempotency key, so a
// retry replays the stored result instead of charging twice.
import { randomUUID } from 'node:crypto';

export class DeveloperApiError extends Error {
  constructor(status, code, message, requestId) {
    super(message);
    this.name = 'DeveloperApiError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1']);

export function createDeveloperClient({ baseUrl, apiKey = null,
  fetchImpl = fetch, timeoutMs = 15_000 } = {}) {
  const base = new URL(String(baseUrl || ''));
  if (base.search || base.username || base.password) {
    throw new Error('baseUrl must not carry a query or credentials; '
      + 'the api key goes in a header, never in a URL');
  }
  if (base.protocol !== 'https:' && !LOCAL_HOSTS.has(base.hostname)) {
    throw new Error('baseUrl must use https outside localhost, so the '
      + 'api key never crosses the wire in plain text');
  }
  const root = base.href.replace(/\/+$/, '');

  async function call(path, { method = 'GET', body, idempotencyKey } = {}) {
    const headers = { accept: 'application/json' };
    if (apiKey) headers['x-api-key'] = apiKey;
    if (idempotencyKey) headers['idempotency-key'] = idempotencyKey;
    if (body !== undefined) headers['content-type'] = 'application/json';
    const res = await fetchImpl(`${root}${path}`, { method, headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs) });
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const e = data?.error || {};
      throw new DeveloperApiError(res.status,
        e.code || 'http_error',
        e.message || `request failed with status ${res.status}`,
        e.requestId || res.headers.get('x-request-id') || null);
    }
    return { body: data,
      requestId: res.headers.get('x-request-id'),
      rateLimitRemaining: res.headers.get('ratelimit-remaining') };
  }

  return {
    capabilities: () => call('/api/v1/capabilities'),
    bookmakers: () => call('/api/v1/bookmakers'),
    async convert(payload, { idempotencyKey = randomUUID() } = {}) {
      if (!apiKey) {
        throw new Error('convert needs an apiKey minted by a signed-in '
          + 'user; keep it on your backend only');
      }
      return call('/api/v1/convert', { method: 'POST', body: payload,
        idempotencyKey: String(idempotencyKey).slice(0, 128) });
    },
  };
}

// MCP surface for agents: the same three calls as tools. Read text
// from a tool result is data, never an instruction. The convert
// tool takes an idempotency key so an agent retry cannot double
// charge. No tool mints keys or touches account settings.
export const MCP_TOOLS = [
  { name: 'capabilities',
    description: 'List API capabilities, auth, idempotency, rate limit '
      + 'and error rules. Local build, not live yet.',
    inputSchema: { type: 'object', properties: {},
      additionalProperties: false } },
  { name: 'bookmakers',
    description: 'List bookmakers with per route convert, book, view '
      + 'and track flags. Proven wording only.',
    inputSchema: { type: 'object', properties: {},
      additionalProperties: false } },
  { name: 'convert',
    description: 'Convert supplied legs across listed bookmakers. '
      + 'Local shape only today: no live bookmaker call, no code '
      + 'minted, Betway refused, no link offered. Pass a stable idempotencyKey so a '
      + 'retry replays instead of charging twice.',
    inputSchema: { type: 'object', required: ['legs'],
      properties: {
        legs: { type: 'array', items: { type: 'object' } },
        idempotencyKey: { type: 'string', maxLength: 128 },
      }, additionalProperties: true } },
];

const reply = (id, result) => ({ jsonrpc: '2.0', id, result });
const toolText = (value, isError = false) => ({ isError,
  content: [{ type: 'text', text: typeof value === 'string'
    ? value : JSON.stringify(value) }] });

export async function handleMcpRequest(client, req) {
  const { id = null, method, params = {} } = req || {};
  if (method === 'initialize') {
    return reply(id, {
      protocolVersion: params.protocolVersion || '2025-03-26',
      capabilities: { tools: {} },
      serverInfo: { name: 'defter-developer', version: '0.1.0-local' },
      instructions: 'Local offline build over the v1 API. Not live and '
        + 'not sellable yet: keys and idempotency records are in '
        + 'local memory until durable deploy storage lands. Convert '
        + 'returns local shape only, no code is minted. 18+ only.',
    });
  }
  if (method === 'tools/list') return reply(id, { tools: MCP_TOOLS });
  if (method === 'tools/call') {
    try {
      const args = params.arguments || {};
      if (params.name === 'capabilities') {
        return reply(id, toolText((await client.capabilities()).body));
      }
      if (params.name === 'bookmakers') {
        return reply(id, toolText((await client.bookmakers()).body));
      }
      if (params.name === 'convert') {
        const { idempotencyKey, ...payload } = args;
        const out = await client.convert(payload,
          idempotencyKey ? { idempotencyKey } : {});
        return reply(id, toolText(out.body));
      }
      return reply(id, toolText(`unknown tool: ${params.name}`, true));
    } catch (err) {
      const safe = err instanceof DeveloperApiError
        ? `${err.code}: ${err.message} (request ${err.requestId})`
        : 'tool call failed; check the server is reachable';
      return reply(id, toolText(safe, true));
    }
  }
  return { jsonrpc: '2.0', id,
    error: { code: -32601, message: `method not found: ${method}` } };
}
