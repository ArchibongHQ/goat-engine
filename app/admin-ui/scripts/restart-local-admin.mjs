#!/usr/bin/env node
// Peter-held credential restart for the loopback admin (127.0.0.1:8789).
//
// Peter runs this himself in a terminal. It asks for a password he chooses,
// twice, with the typing hidden. The plaintext is never printed, never put
// in a file, never put on a command line, and never sent anywhere. Only a
// scrypt hash is handed to the restarted admin process, in its environment.
// Do not paste the password into chat, and do not pipe it into this script:
// a piped or redirected run is refused on purpose.
//
//   node app/admin-ui/scripts/restart-local-admin.mjs           restart
//   node app/admin-ui/scripts/restart-local-admin.mjs --check   report only
import { spawn, execFileSync } from 'node:child_process';
import { closeSync, mkdirSync, openSync, readFileSync, readlinkSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { hashLocalPassword } from '../server.mjs';

const PORT = Number(process.env.PORT || 8789);
const BASE = `http://127.0.0.1:${PORT}`;
const adminDir = dirname(dirname(fileURLToPath(import.meta.url)));
const stateDir = process.env.GOAT_ADMIN_STATE_DIR
  || join(homedir(), '.local', 'state', 'goat-admin');
const pidFile = join(stateDir, 'admin.pid');
const logFile = join(stateDir, 'admin.log');
const auditFile = process.env.ADMIN_AUDIT_LOG_PATH || join(stateDir, 'audit.jsonl');
const agentRepairFile = process.env.ADMIN_AGENT_REPAIR_PATH || join(stateDir, 'agent-repair.json');

const say = (line) => console.log(line);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function status(path, options) {
  try {
    const res = await fetch(BASE + path, options);
    return res.status;
  } catch { return 0; }
}

// Pids listening on the port, from ss. Empty when nothing listens.
function listenerPids() {
  try {
    const out = execFileSync('ss', ['-tlnp', `sport = :${PORT}`], { encoding: 'utf8' });
    return [...new Set([...out.matchAll(/pid=(\d+)/g)].map((m) => Number(m[1])))];
  } catch { return []; }
}

// Only ever stop a process that is plainly this admin server.
function isAdminProcess(pid) {
  try {
    const cmd = readFileSync(`/proc/${pid}/cmdline`, 'utf8').replaceAll('\0', ' ');
    if (!cmd.includes('server.mjs')) return false;
    // Spawned with cwd adminDir and a bare server.mjs, so the working
    // directory is the identity check, not the command line alone.
    return readlinkSync(`/proc/${pid}/cwd`) === adminDir || cmd.includes(join(adminDir, 'server.mjs'));
  } catch { return false; }
}

async function check() {
  const pids = listenerPids();
  say(`Admin port ${PORT}: ${pids.length ? `listening, pid ${pids.join(', ')}` : 'nothing listening'}`);
  say(`Login page GET / : HTTP ${await status('/')}`);
  say(`Anonymous GET /api/milestones: HTTP ${await status('/api/milestones')} (401 is correct)`);
  say(`Anonymous GET /api/heartbeat: HTTP ${await status('/api/heartbeat')} (401 is correct)`);
  say('Credential values are never read or printed by this check.');
  return pids.length > 0;
}

// Hidden prompt on the real terminal. Refuses anything else.
function askHidden(question) {
  return new Promise((resolve, reject) => {
    if (!process.stdin.isTTY || !process.stdout.isTTY) {
      reject(new Error('Run this in a real terminal and type the password yourself. Piped input is refused so the password cannot come from a file or a chat paste.'));
      return;
    }
    const stdin = process.stdin;
    // Raw mode first, prompt second: no window where typing echoes.
    stdin.setRawMode(true);
    process.stdout.write(question);
    stdin.resume();
    stdin.setEncoding('utf8');
    let value = '';
    const done = (err) => {
      stdin.setRawMode(false);
      stdin.pause();
      stdin.removeListener('data', onData);
      process.stdout.write('\n');
      if (err) reject(err); else resolve(value);
    };
    const onData = (chunk) => {
      for (const ch of chunk) {
        if (ch === '\r' || ch === '\n') return done();
        if (ch === '\u0003') return done(new Error('Cancelled. Nothing was changed.'));
        if (ch === '\u007f' || ch === '\b') value = value.slice(0, -1);
        else if (ch >= ' ') value += ch;
      }
    };
    stdin.on('data', onData);
  });
}

async function restart() {
  say('This sets the local admin password to one only you know, then restarts');
  say(`the admin on ${BASE} (this machine only, never public).`);
  say('Use a long passphrase you keep in your password manager. Minimum 12 characters.');
  let password = await askHidden('New admin password (typing hidden): ');
  let again = await askHidden('Type it again: ');
  if (password !== again) throw new Error('The two entries did not match. Nothing was changed. Run it again.');
  if (password.length < 12) throw new Error('Too short. Use at least 12 characters. Nothing was changed.');

  const hash = hashLocalPassword(password);

  mkdirSync(stateDir, { recursive: true, mode: 0o700 });
  for (const pid of listenerPids()) {
    if (!isAdminProcess(pid)) {
      throw new Error(`Port ${PORT} is held by pid ${pid}, which is not this admin server. Refusing to stop it. Nothing was changed.`);
    }
    process.kill(pid, 'SIGTERM');
    say(`Stopped the old admin process (pid ${pid}).`);
  }
  for (let i = 0; i < 50 && listenerPids().length; i += 1) await sleep(100);
  if (listenerPids().length) throw new Error(`Port ${PORT} did not free up. The new admin was not started.`);

  const logFd = openSync(logFile, 'a', 0o600);
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd: adminDir,
    detached: true,
    stdio: ['ignore', logFd, logFd],
    env: {
      ...process.env,
      PORT: String(PORT),
      ADMIN_UI_LOCAL_PASSWORD_HASH: hash,
      ADMIN_UI_LOCAL_PASSWORD: '',
      ADMIN_AUDIT_LOG_PATH: auditFile,
      ADMIN_AGENT_REPAIR_PATH: agentRepairFile,
    },
  });
  child.unref();
  closeSync(logFd);
  writeFileSync(pidFile, `${child.pid}\n`, { mode: 0o600 });
  say(`Started the admin (pid ${child.pid}). Log: ${logFile}`);

  // Prove it, without printing the password or the hash.
  let page = 0;
  for (let i = 0; i < 50 && page !== 200; i += 1) { page = await status('/'); if (page !== 200) await sleep(100); }
  const anon = await status('/api/milestones');
  const login = await fetch(`${BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password }),
  });
  const body = await login.json().catch(() => ({}));
  const milestones = body.token
    ? await status('/api/milestones', { headers: { authorization: `Bearer ${body.token}` } })
    : 0;
  if (body.token) {
    // Logout is a mutating post, so it carries JSON like every other
    // admin post. Without it the guard refuses and the session the
    // proof just opened would stay open.
    await fetch(`${BASE}/api/auth/logout`, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${body.token}`,
        'content-type': 'application/json',
      },
      body: '{}',
    }).catch(() => {});
  }
  password = ''; again = '';
  say(`Proof: login page HTTP ${page}, anonymous milestones HTTP ${anon} (401 is correct),`);
  say(`your new password logs in as admin: HTTP ${login.status}, milestones with session: HTTP ${milestones}.`);
  if (page !== 200 || anon !== 401 || login.status !== 200 || milestones !== 200) {
    throw new Error(`Proof failed. See the log: ${logFile}`);
  }
  say(`Ready. Open ${BASE} and sign in as admin with the password you just set.`);
  say('The same password is the step-up confirmation. Viewer and operator share it locally.');
}

const mode = process.argv[2];
if (mode === '--check') {
  process.exit(await check() ? 0 : 1);
} else if (!mode) {
  await restart().catch((err) => { console.error(`Stopped: ${err.message}`); process.exit(1); });
} else {
  console.error('Usage: restart-local-admin.mjs [--check]');
  process.exit(2);
}
