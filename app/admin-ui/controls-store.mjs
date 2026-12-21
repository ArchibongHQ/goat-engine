// Durable local storage for admin control settings. The file holds kill
// switches, feature flags, the cost feed, abuse rules, and harm controls.
// Writes replace the whole file atomically, so a crash during a write
// cannot leave half a settings file behind. A file that cannot be read
// or parsed is reported as corrupt. The caller must then block control
// changes instead of silently resetting safety settings to defaults.
import {
  closeSync, existsSync, fsyncSync, mkdirSync, openSync, readFileSync,
  renameSync, unlinkSync, writeSync,
} from 'node:fs';
import { dirname } from 'node:path';

export function loadControlsFile(path) {
  if (!path) return { status: 'memory', data: null };
  if (!existsSync(path)) return { status: 'durable', data: null };
  try {
    const data = JSON.parse(readFileSync(path, 'utf8'));
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      return { status: 'corrupt', data: null };
    }
    return { status: 'durable', data };
  } catch {
    return { status: 'corrupt', data: null };
  }
}

export function saveControlsFile(path, data) {
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const tmp = `${path}.${process.pid}.tmp`;
  const fd = openSync(tmp, 'w', 0o600);
  try {
    writeSync(fd, `${JSON.stringify(data, null, 2)}\n`);
    fsyncSync(fd);
  } finally {
    closeSync(fd);
  }
  try {
    renameSync(tmp, path);
  } catch (error) {
    try { unlinkSync(tmp); } catch { /* The write error below is the real one. */ }
    throw error;
  }
}
