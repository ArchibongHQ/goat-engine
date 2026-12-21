// Durable local storage for records the admin creates: self-exclusions,
// announcements, milestones, beta consent records, and the local queue
// items with their decisions. The file mechanics are the same atomic
// whole-file replace the controls store uses, so a crash during a write
// cannot leave half a records file behind. A file that cannot be read
// or parsed is reported as corrupt. The caller must then block record
// changes instead of silently dropping an active self-exclusion or a
// consent record.
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';

export function loadRecordsFile(path) {
  return loadControlsFile(path);
}

export function saveRecordsFile(path, data) {
  saveControlsFile(path, data);
}
