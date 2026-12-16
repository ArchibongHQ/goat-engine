// Local composition entry for board-chat: the one place a running
// local app creates board-chat, so replay persistence cannot be
// forgotten by a caller. Localhost first, $0 spend, no hosting, no
// secrets: the caller injects envelope, keyring, billing and
// providers (the public-app and backend shapes), and this module
// always wires sequenceStorePath from the environment.
//
// The store path comes from GOAT_BOARD_CHAT_SEQUENCE_STORE_PATH (env
// name only here, never a value in code) and defaults to a local data
// file beside this package. A missing or invalid path fails closed
// before any chat agent, billing check or provider exists.
import { createServer } from 'node:http';
import { accessSync, constants, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createBoardChat } from './index.js';

export const SEQUENCE_STORE_PATH_ENV = 'GOAT_BOARD_CHAT_SEQUENCE_STORE_PATH';
export const DEFAULT_SEQUENCE_STORE_PATH = join(
  dirname(fileURLToPath(import.meta.url)), '..', 'data', 'board-chat-sequence.json',
);

export function resolveSequenceStorePath(env = process.env) {
  if (!env || typeof env !== 'object') {
    throw new Error('sequence store path: env object required, failing closed');
  }
  const raw = env[SEQUENCE_STORE_PATH_ENV];
  if (raw === undefined) return DEFAULT_SEQUENCE_STORE_PATH;
  if (typeof raw !== 'string' || !raw.trim() || raw.includes('\0')) {
    throw new Error(`sequence store path missing or invalid in ${SEQUENCE_STORE_PATH_ENV}, failing closed`);
  }
  return resolve(raw.trim());
}

// The path must be usable before the bundle sequence is claimed: an
// existing store must be a file, and the nearest existing ancestor
// of a fresh store must be a writable directory the store can create
// its file under. Anything else fails closed, nothing is consumed.
function assertUsableStorePath(path) {
  let ancestor = path;
  for (;;) {
    try {
      const stat = statSync(ancestor);
      if (ancestor === path && !stat.isFile()) {
        throw new Error(`sequence store path is not a file, failing closed: ${path}`);
      }
      if (!stat.isDirectory() && ancestor !== path) {
        throw new Error(`sequence store path parent is not a directory, failing closed: ${path}`);
      }
      accessSync(ancestor === path ? dirname(path) : ancestor, constants.W_OK);
      return;
    } catch (err) {
      if (err.code !== 'ENOENT') {
        if (/sequence store path/.test(err.message)) throw err;
        throw new Error(`sequence store path unusable (${err.code ?? err.message}), failing closed: ${path}`);
      }
      const parent = dirname(ancestor);
      if (parent === ancestor) {
        throw new Error(`sequence store path has no existing ancestor, failing closed: ${path}`);
      }
      ancestor = parent;
    }
  }
}

export function createLocalBoardChat({ env = process.env, ...deps } = {}) {
  if (deps.consumer || deps.sequenceStore || deps.sequenceStorePath) {
    throw new Error('local entry owns the sequence store: pass neither consumer, sequenceStore nor sequenceStorePath');
  }
  const sequenceStorePath = resolveSequenceStorePath(env);
  assertUsableStorePath(sequenceStorePath);
  const boardChat = createBoardChat({ ...deps, sequenceStorePath });
  return { ...boardChat, sequenceStorePath };
}

// Smallest local server over the composition, in the public-app and
// backend shape: node:http, JSON in and out, /health, 127.0.0.1 when
// run by a caller. Tier fencing stays inside board-chat handle, so
// Free Trial replies carry no codes on this surface either.
export function createLocalBoardChatServer(options = {}) {
  const boardChat = createLocalBoardChat(options);
  const json = (res, code, body) => {
    res.writeHead(code, { 'content-type': 'application/json' });
    res.end(JSON.stringify(body));
  };
  const readBody = (req) => new Promise((resolveBody) => {
    let data = '';
    req.on('data', (chunk) => { data += chunk; if (data.length > 65536) req.destroy(); });
    req.on('end', () => {
      try { resolveBody(JSON.parse(data || '{}')); } catch { resolveBody(null); }
    });
  });
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    try {
      if (url.pathname === '/health' && req.method === 'GET') {
        return json(res, 200, {
          ok: true, mode: 'local-only', money: false, subscriberData: false,
          boardDate: boardChat.boardDate, sequence: boardChat.sequence,
        });
      }
      if (url.pathname === '/api/board-chat' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body || typeof body !== 'object' || Array.isArray(body)) {
          return json(res, 400, { error: 'invalid_json' });
        }
        return json(res, 200, await boardChat.handle(body));
      }
      return json(res, 404, { error: 'not_found' });
    } catch {
      // No error text out: it could carry board content a tier may
      // not see. The caller logs server side if it needs detail.
      return json(res, 500, { error: 'server_error' });
    }
  });
  server.boardChat = boardChat;
  return server;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  // No fake standalone run: a signed envelope, keyring, billing and
  // providers are injected by the composing local app, never read
  // from env values or invented here.
  console.error(
    'board-chat local entry: compose createLocalBoardChatServer({ env, envelope, keyring, billing, providers }) '
    + `from the local app; set ${SEQUENCE_STORE_PATH_ENV} or use the local data default.`,
  );
  process.exitCode = 1;
}
