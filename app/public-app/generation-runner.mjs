// Lane1154 generation runner caller. This is the repository call
// site for completeGeneration: the generation runner hands over a
// named file of finished board records, viewed or unviewed, plus
// its own bundle signing step and serving pointer step, and this
// caller runs the fixed order inside completeGeneration: sign
// first, publish identity second, move the serving pointer third.
// Identity is built locally there, so the code is stripped before
// any request and only identity crosses the wire. An empty batch
// refuses by name and is never generation proof. Rows are judged
// by ok and reason together, never by recorded alone, because
// exact republication reads recorded false beside ok true. A
// record failure still moves the pointer; generationRecordFailed alarms
// the generation fault and claim self-record still reveals once. A
// missing secret makes no fetch at all. The
// secret reaches this caller through the environment only and is
// never printed. Saved job body adoption stays under its body
// gate, and vault provisioning on both sides remains owed: until
// then this caller is built and tested, not live.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { completeGeneration } from './publish-board-identity.mjs';

const refuse = (reason) => ({ ok: false, generationProof: false,
  reason, generationRecordFailed: true, results: [] });

// Reads finished boards from the named input file, either a bare
// array or an object with a boards array, and completes the
// generation. The summary carries closed fields only: no code and
// no secret value can ride in it.
export async function runGenerationCompletion({ boardsPath,
  signBundle, moveServingPointer, publishIdentity = null,
  url = null, secret = null, fetchImpl = fetch } = {}) {
  let boards;
  try {
    const parsed = JSON.parse(readFileSync(boardsPath, 'utf8'));
    boards = Array.isArray(parsed) ? parsed : parsed?.boards;
  } catch {
    return refuse('generation_runner_input_unreadable');
  }
  if (!Array.isArray(boards)) {
    return refuse('generation_runner_input_unreadable');
  }
  if (!boards.length) return refuse('generation_runner_empty_batch');
  const result = await completeGeneration({ boards, signBundle,
    moveServingPointer, publishIdentity, url, secret, fetchImpl });
  const generationProof = result.ok === true
    && result.reason === null
    && result.results.length > 0
    && result.results.every((row) => row.reason === null);
  return { ok: generationProof, generationProof,
    reason: generationProof ? null : result.reason,
    generationRecordFailed:
      result.generationRecordFailed === true,
    results: result.results };
}

// Command line entry for the generation runner. The steps module
// is runner owned and exports signBundle and moveServingPointer.
// Exit zero only on generation proof; every refusal and failure
// exits two so generation can hold the trial path while the board
// itself still serves.
async function main(argv) {
  const arg = (name) => {
    const i = argv.indexOf(name);
    return i >= 0 ? argv[i + 1] : null;
  };
  const boardsPath = arg('--boards');
  const stepsPath = arg('--steps');
  const url = arg('--url')
    || process.env.GOAT_BOARD_IDENTITY_URL || null;
  if (!boardsPath || !stepsPath) {
    console.error('usage: generation-runner.mjs --boards boards.json '
      + '--steps steps.mjs [--url URL]');
    return 2;
  }
  let steps;
  try {
    steps = await import(pathToFileURL(resolve(stepsPath)).href);
  } catch {
    console.log(JSON.stringify(
      refuse('generation_runner_steps_unreadable')));
    return 2;
  }
  const result = await runGenerationCompletion({ boardsPath,
    signBundle: steps.signBundle,
    moveServingPointer: steps.moveServingPointer,
    url, secret: process.env.GOAT_BOARD_IDENTITY_SECRET || null });
  console.log(JSON.stringify(result));
  return result.generationProof ? 0 : 2;
}

if (process.argv[1]
  && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2));
}
