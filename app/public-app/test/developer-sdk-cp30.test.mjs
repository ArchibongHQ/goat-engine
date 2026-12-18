// CP-30: developer SDK and MCP, offline local slice over CP-35.
// The client talks to /api/v1 with the key in a header only. The MCP
// handler exposes the same calls as tools for agents. Nothing here
// is published or sellable: CP-35 keys and idempotency live in
// local memory until durable deploy storage, so this stays BUILT.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDeveloperClient, DeveloperApiError, MCP_TOOLS,
  handleMcpRequest } from '../developer-sdk.mjs';

const jsonRes = (status, body, headers = {}) => ({
  status, ok: status < 300,
  headers: { get: (n) => headers[n.toLowerCase()] ?? null },
  json: async () => body,
});

test('client sends key and idempotency headers, never in the URL', async () => {
  const calls = [];
  const client = createDeveloperClient({
    baseUrl: 'http://127.0.0.1:8788', apiKey: 'testtesttesttest',
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return jsonRes(200, { ok: true, label: 'local shape' },
        { 'x-request-id': 'req_1', 'ratelimit-remaining': '119' });
    },
  });
  const out = await client.convert({ legs: [{ market: '1x2' }] },
    { idempotencyKey: 'order-42' });
  assert.equal(out.body.ok, true);
  assert.equal(out.requestId, 'req_1');
  assert.equal(out.rateLimitRemaining, '119');
  assert.equal(calls[0].url, 'http://127.0.0.1:8788/api/v1/convert');
  assert.ok(!calls[0].url.includes('testtest'));
  assert.equal(calls[0].init.headers['x-api-key'], 'testtesttesttest');
  assert.equal(calls[0].init.headers['idempotency-key'], 'order-42');
  // A missing idempotency key is generated, never left blank.
  await client.convert({ legs: [] });
  assert.match(calls[1].init.headers['idempotency-key'], /^[0-9a-f-]{36}$/);
  await client.capabilities();
  assert.equal(calls[2].url.endsWith('/api/v1/capabilities'), true);
  await client.bookmakers();
  assert.equal(calls[3].url.endsWith('/api/v1/bookmakers'), true);
});

test('client refuses plain http off localhost and keyless convert', async () => {
  assert.throws(() => createDeveloperClient(
    { baseUrl: 'http://example.com', apiKey: 'k' }), /https/);
  assert.throws(() => createDeveloperClient(
    { baseUrl: 'https://example.com/?x-api-key=k', apiKey: 'k' }), /URL/);
  const noKey = createDeveloperClient({ baseUrl: 'https://example.com',
    fetchImpl: async () => jsonRes(200, {}) });
  await assert.rejects(() => noKey.convert({ legs: [] }), /apiKey/);
});

test('error envelope becomes a typed error with code and request id', async () => {
  const client = createDeveloperClient({
    baseUrl: 'https://example.com', apiKey: 'testtesttesttest',
    fetchImpl: async () => jsonRes(409,
      { error: { code: 'idempotency_reused', message: 'same key, new body',
        requestId: 'req_9' } }, { 'retry-after': '30' }),
  });
  await assert.rejects(() => client.convert({ legs: [] }), (err) => {
    assert.ok(err instanceof DeveloperApiError);
    assert.equal(err.status, 409);
    assert.equal(err.code, 'idempotency_reused');
    assert.equal(err.requestId, 'req_9');
    assert.ok(!err.message.includes('testtest'));
    return true;
  });
});

test('MCP lists tools and calls through the client, errors stay clean', async () => {
  assert.deepEqual(MCP_TOOLS.map((t) => t.name),
    ['capabilities', 'bookmakers', 'convert']);
  const client = createDeveloperClient({
    baseUrl: 'http://localhost:8788', apiKey: 'testtesttesttest',
    fetchImpl: async (url) => url.endsWith('/convert')
      ? jsonRes(200, { converted: [], label: 'local shape only' })
      : jsonRes(200, { version: 'v1' }),
  });
  const init = await handleMcpRequest(client,
    { jsonrpc: '2.0', id: 1, method: 'initialize', params: {} });
  assert.equal(init.result.serverInfo.name, 'defter-developer');
  assert.match(init.result.instructions, /not live|local/i);
  const list = await handleMcpRequest(client,
    { jsonrpc: '2.0', id: 2, method: 'tools/list' });
  assert.equal(list.result.tools.length, 3);
  const call = await handleMcpRequest(client, { jsonrpc: '2.0', id: 3,
    method: 'tools/call',
    params: { name: 'convert', arguments: { legs: [{ market: '1x2' }],
      idempotencyKey: 'mcp-1' } } });
  assert.equal(call.result.isError, false);
  assert.match(call.result.content[0].text, /local shape only/);
  const bad = await handleMcpRequest(client, { jsonrpc: '2.0', id: 4,
    method: 'tools/call', params: { name: 'nope', arguments: {} } });
  assert.equal(bad.result.isError, true);
  assert.ok(!JSON.stringify(bad).includes('testtest'));
  const unknown = await handleMcpRequest(client,
    { jsonrpc: '2.0', id: 5, method: 'resources/list' });
  assert.equal(unknown.error.code, -32601);
});
