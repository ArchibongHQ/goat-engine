// Lane1791: the internal board identity route the server serves
// must appear in the OpenAPI contract in its exact server shape.
// Secret header name only, never a value. Identity fields only,
// booking code stripped and forbidden. Responses truthful.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PUBLIC_ROUTES, buildOpenApi, openApiDrift } from '../openapi.mjs';

const PATH = '/api/internal/board-identity';
const FIELDS = ['boardDate', 'status', 'generationId', 'category',
  'codeHash', 'legIdentityHash', 'legIdentityHashLimit', 'legCount',
  'combinedOdds', 'legTuples'];

test('board identity route is in the table, secret header auth', () => {
  const route = PUBLIC_ROUTES.find((r) => r.path === PATH);
  assert.ok(route, 'missing OpenAPI row for ' + PATH);
  assert.equal(route.method, 'POST');
  assert.equal(route.auth, 'webhook');
  assert.match(route.summary, /x-board-identity-secret/);
});

test('operation names header only, identity fields, code stripped', () => {
  const op = buildOpenApi().paths[PATH]?.post;
  assert.ok(op, 'missing OpenAPI operation for POST ' + PATH);
  const header = (op.parameters || [])
    .find((p) => p.in === 'header' && p.name === 'x-board-identity-secret');
  assert.ok(header, 'secret header parameter missing');
  assert.equal(header.required, true);
  assert.equal(header.schema?.type, 'string');
  assert.equal(header.schema?.example, undefined);
  assert.equal(header.schema?.default, undefined);
  const schema = op.requestBody?.content?.['application/json']?.schema;
  assert.ok(schema, 'request body schema missing');
  assert.deepEqual(Object.keys(schema.properties).sort(), [...FIELDS].sort());
  assert.equal(schema.additionalProperties, false);
  assert.ok(!('code' in schema.properties));
  assert.ok(!('shareCode' in schema.properties));
  assert.ok(!('loadUrl' in schema.properties));
  assert.deepEqual(schema.properties.status.enum,
    ['coded', 'withheld', 'empty', 'unknown', 'identity_unbound']);
  assert.deepEqual(schema.properties.category.enum, ['three_odds']);
  assert.match(JSON.stringify(op), /code stripped|code.*forbidden/i);
});

test('responses are the exact server answers', () => {
  const op = buildOpenApi().paths[PATH]?.post;
  assert.ok(op, 'missing OpenAPI operation for POST ' + PATH);
  assert.deepEqual(Object.keys(op.responses).sort(),
    ['200', '400', '401', '422']);
  assert.match(op.responses['401'].description,
    /board_identity_auth_required/);
  assert.match(op.responses['400'].description, /invalid_json/);
  assert.match(op.responses['422'].description,
    /board_identity_code_forbidden/);
  assert.match(op.responses['200'].description, /recorded/);
});

test('no drift between server routes and the table', () => {
  const source = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.deepEqual(openApiDrift(source), []);
});
