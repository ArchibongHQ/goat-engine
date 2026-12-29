// Lane1154 generation runner caller. Synthetic boards, synthetic
// code and secret only, asserted absent by boolean. No network:
// every publish path here is injected or a fake fetch.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { runGenerationCompletion } from '../generation-runner.mjs';

const legs = () => [
  { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5',
    outcome: 'Over 1.5' },
];
const coded = (date, code) => ({
  status: 'published', date, generationId: `gen-${date}`,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: legs(), combinedOdds: 3.1 },
  slips: [],
});
const inputFile = (value) => {
  const dir = mkdtempSync(join(tmpdir(), 'lane1154-'));
  const path = join(dir, 'finished-boards.json');
  writeFileSync(path, typeof value === 'string'
    ? value : JSON.stringify(value));
  return path;
};
const steps = (events) => ({
  signBundle: async (board) => {
    events.push(`sign:${board.date}`);
    return { signedFor: board.date };
  },
  moveServingPointer: async (board) => {
    events.push(`pointer:${board.date}`);
  },
});

test('reads named input, sign publish pointer, identity only',
  async () => {
    const events = [];
    const seen = [];
    const boardsPath = inputFile({ boards: [
      coded('2026-12-27', 'SYNTHETIC-DAY-TWO'),
      coded('2026-12-26', 'SYNTHETIC-DAY-ONE'),
    ] });
    const result = await runGenerationCompletion({
      boardsPath,
      ...steps(events),
      publishIdentity: async (identity) => {
        events.push(`publish:${identity.boardDate}`);
        seen.push(identity);
        return { ok: true, recorded: true, reason: null };
      },
    });
    assert.equal(result.ok, true);
    assert.equal(result.generationProof, true);
    assert.equal(result.reason, null);
    assert.equal(result.generationRecordFailed, false);
    assert.deepEqual(events, [
      'sign:2026-12-26', 'publish:2026-12-26', 'pointer:2026-12-26',
      'sign:2026-12-27', 'publish:2026-12-27', 'pointer:2026-12-27',
    ]);
    assert.equal(JSON.stringify(seen).includes('SYNTHETIC-DAY'),
      false);
    assert.equal(JSON.stringify(result).includes('SYNTHETIC-DAY'),
      false);
  });

test('empty batch refuses as generation proof, no step runs',
  async () => {
    for (const value of [[], { boards: [] }]) {
      const events = [];
      const result = await runGenerationCompletion({
        boardsPath: inputFile(value),
        ...steps(events),
        publishIdentity: async () => { events.push('publish'); },
      });
      assert.equal(result.ok, false);
      assert.equal(result.generationProof, false);
      assert.equal(result.reason, 'generation_runner_empty_batch');
      assert.equal(result.generationRecordFailed, true);
      assert.deepEqual(result.results, []);
      assert.deepEqual(events, []);
    }
  });

test('exact republication recorded false still proves by ok and reason',
  async () => {
    const events = [];
    const result = await runGenerationCompletion({
      boardsPath: inputFile([coded('2026-12-26', 'SYNTHETIC-A')]),
      ...steps(events),
      publishIdentity: async () => ({ ok: true, recorded: false,
        reason: null }),
    });
    assert.equal(result.results[0].recorded, false);
    assert.equal(result.results[0].reason, null);
    assert.equal(result.ok, true);
    assert.equal(result.generationProof, true);
  });

test('record failure moves pointer and alarms record failure', async () => {
    const events = [];
    const result = await runGenerationCompletion({
      boardsPath: inputFile([
        coded('2026-12-26', 'SYNTHETIC-A'),
        coded('2026-12-27', 'SYNTHETIC-B'),
      ]),
      ...steps(events),
      publishIdentity: async (identity) => {
        events.push(`publish:${identity.boardDate}`);
        return { ok: false, recorded: false,
          reason: 'board_record_failed' };
      },
    });
    assert.equal(result.ok, false);
    assert.equal(result.generationProof, false);
    assert.equal(result.generationRecordFailed, true);
    assert.equal(result.results[0].pointerMoved, true);
    assert.deepEqual(events, ['sign:2026-12-26',
      'publish:2026-12-26', 'pointer:2026-12-26']);
  });

test('missing secret makes no fetch, pointer moves, generation record failed alarms',
  async () => {
    const events = [];
    let fetches = 0;
    const result = await runGenerationCompletion({
      boardsPath: inputFile([coded('2026-12-26', 'SYNTHETIC-A')]),
      ...steps(events),
      url: 'https://example.invalid/internal/board-identity',
      secret: null,
      fetchImpl: async () => { fetches += 1; throw new Error('no'); },
    });
    assert.equal(fetches, 0);
    assert.equal(result.ok, false);
    assert.equal(result.generationProof, false);
    assert.equal(result.generationRecordFailed, true);
    assert.equal(result.results[0].pointerMoved, true);
    assert.deepEqual(events, ['sign:2026-12-26', 'pointer:2026-12-26']);
  });

test('default publish path sends identity only, code stripped',
  async () => {
    const events = [];
    const bodies = [];
    let secretHeaderPresent = false;
    const result = await runGenerationCompletion({
      boardsPath: inputFile([coded('2026-12-26', 'SYNTHETIC-A')]),
      ...steps(events),
      url: 'https://example.invalid/internal/board-identity',
      secret: 'synthetic-secret-value',
      fetchImpl: async (url, init) => {
        bodies.push(init.body);
        secretHeaderPresent = Boolean(
          init.headers['x-board-identity-secret']);
        const identity = JSON.parse(init.body);
        return { status: 200, json: async () => ({
          ok: true, recorded: true, mismatch: false,
          status: identity.status, boardDate: identity.boardDate,
          reason: null,
        }) };
      },
    });
    assert.equal(result.ok, true);
    assert.equal(result.generationProof, true);
    assert.equal(secretHeaderPresent, true);
    assert.equal(bodies.length, 1);
    assert.equal(bodies[0].includes('SYNTHETIC-A'), false);
    assert.equal(JSON.stringify(result)
      .includes('synthetic-secret-value'), false);
  });

test('unreadable or malformed input refuses before any step',
  async () => {
    const cases = [
      join(tmpdir(), 'lane1154-missing-input.json'),
      inputFile('not json'),
      inputFile({ boards: 'nope' }),
      inputFile(42),
    ];
    for (const boardsPath of cases) {
      const events = [];
      const result = await runGenerationCompletion({
        boardsPath,
        ...steps(events),
        publishIdentity: async () => { events.push('publish'); },
      });
      assert.equal(result.ok, false);
      assert.equal(result.generationProof, false);
      assert.equal(result.reason, 'generation_runner_input_unreadable');
      assert.deepEqual(events, []);
    }
  });

test('command line refuses empty batch with exit two', () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane1154-cli-'));
  const boardsPath = join(dir, 'finished-boards.json');
  const stepsPath = join(dir, 'steps.mjs');
  writeFileSync(boardsPath, '[]');
  writeFileSync(stepsPath, [
    'export const signBundle = async () => ({});',
    'export const moveServingPointer = async () => {};',
    '',
  ].join('\n'));
  const run = spawnSync(process.execPath, [
    fileURLToPath(new URL('../generation-runner.mjs', import.meta.url)),
    '--boards', boardsPath, '--steps', stepsPath,
  ], { encoding: 'utf8', env: { ...process.env,
    GOAT_BOARD_IDENTITY_SECRET: 'synthetic-secret-value' } });
  assert.equal(run.status, 2);
  const printed = JSON.parse(run.stdout);
  assert.equal(printed.ok, false);
  assert.equal(printed.generationProof, false);
  assert.equal(printed.reason, 'generation_runner_empty_batch');
  assert.equal(run.stdout.includes('synthetic-secret-value'), false);
});
