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

test('lane1818 operation is not shared mutable across builds', () => {
  const first = buildOpenApi().paths[PATH].post;
  first.responses['200'].description = 'mutated';
  first.parameters[0].name = 'mutated';
  first.requestBody.content['application/json'].schema
    .properties.status.enum.push('mutated');
  const second = buildOpenApi().paths[PATH].post;
  assert.notEqual(second.responses, first.responses);
  assert.match(second.responses['200'].description, /recorded/);
  assert.equal(second.parameters[0].name, 'x-board-identity-secret');
  assert.ok(!second.requestBody.content['application/json'].schema
    .properties.status.enum.includes('mutated'));
});

test('lane1818 schema is exact server conditional shape', () => {
  const schema = buildOpenApi().paths[PATH].post.requestBody
    .content['application/json'].schema;
  const text = JSON.stringify(schema);
  assert.match(text, /"minLength":1/);
  assert.match(text, /\[0-9a-f\]\{64\}/);
  assert.ok(Array.isArray(schema.allOf) && schema.allOf.length >= 2,
    'conditional coded and non coded branches missing');
  const coded = schema.allOf.find((b) => JSON.stringify(b)
    .includes('"const":"coded"'));
  const nonCoded = schema.allOf.find((b) => b !== coded
    && JSON.stringify(b).includes('withheld'));
  assert.ok(coded, 'coded branch missing');
  assert.ok(nonCoded, 'non coded branch missing');
  const codedText = JSON.stringify(coded);
  for (const f of ['generationId', 'codeHash', 'legCount']) {
    assert.ok(codedText.includes(f), 'coded branch missing ' + f);
  }
  const nonText = JSON.stringify(nonCoded);
  for (const f of ['codeHash', 'legIdentityHash',
    'legIdentityHashLimit', 'legCount', 'combinedOdds', 'legTuples']) {
    assert.ok(nonText.includes(f), 'non coded branch missing ' + f);
  }
  assert.match(nonText, /"type":"null"/);
  const tuples = schema.properties.legTuples;
  const tupleText = JSON.stringify(tuples);
  assert.match(tupleText, /"minItems":1/);
  assert.match(tuples.description || '', /legCount/);
  assert.match(tupleText, /prefixItems/);
});

test('lane1818 response wording names exact server answers', () => {
  const op = buildOpenApi().paths[PATH].post;
  assert.match(op.responses['400'].description, /65536/);
  assert.match(op.responses['400'].description, /invalid_json/);
  assert.match(op.responses['422'].description, /empty body/i);
  for (const reason of ['board_identity_code_forbidden',
    'board_identity_malformed', 'board_identity_mismatch',
    'board_malformed', 'board_unavailable',
    'board_publication_future_date',
    'board_publication_out_of_order', 'b8_store_corrupt',
    'board_record_failed']) {
    assert.ok(op.responses['422'].description.includes(reason),
      '422 missing ' + reason);
  }
});

test('lane2519 schema bounds match server enforcement', () => {
  const op = buildOpenApi().paths[PATH].post;
  const header = op.parameters.find((p) => p.in === 'header');
  assert.equal(header.schema.minLength, 1);
  const schema = op.requestBody.content['application/json'].schema;
  assert.equal(schema.properties.boardDate.pattern,
    '^\\d{4}-\\d{2}-\\d{2}$');
  assert.equal(schema.properties.boardDate.minLength, 10);
  assert.equal(schema.properties.boardDate.maxLength, 10);
  for (const code of ['200', '400', '401', '422']) {
    const body = op.responses[code].content?.['application/json']?.schema;
    assert.ok(body, code + ' response schema missing');
    assert.equal(body.additionalProperties, false);
  }
  const ok = op.responses['200'].content['application/json'].schema;
  assert.deepEqual(Object.keys(ok.properties).sort(),
    ['boardDate', 'mismatch', 'ok', 'reason', 'recorded', 'status']);
  assert.equal(ok.properties.boardDate.pattern, '^\\d{4}-\\d{2}-\\d{2}$');
  assert.ok(ok.properties.reason.enum.includes(null));
  assert.ok(ok.properties.reason.enum.includes('board_withheld'));
  const refused = op.responses['422'].content['application/json'].schema;
  assert.ok(refused.properties.reason.enum
    .includes('board_identity_malformed'));
  assert.equal(op.responses['401'].content['application/json']
    .schema.properties.error.const, 'board_identity_auth_required');
  assert.equal(op.responses['400'].content['application/json']
    .schema.properties.error.const, 'invalid_json');
});

test('lane2550 response schemas match real server answer shapes', () => {
  const op = buildOpenApi().paths[PATH].post;
  const bad = op.responses['400'].content['application/json'].schema;
  // Server returns json(res, 400, { error: 'invalid_json' }) verbatim.
  assert.deepEqual(bad.required, ['error']);
  assert.deepEqual(Object.keys(bad.properties), ['error']);
  const refused = op.responses['422'].content['application/json'].schema;
  assert.deepEqual(refused.properties.status.enum,
    [null, 'coded', 'withheld', 'empty', 'unknown',
      'identity_unbound', 'identity_mismatch', 'malformed']);
});
