// Q49: screenshot pipeline placeholder. Beta ships the job contract, the
// redaction rules and the status machine. Capture itself is gated on the
// live browser and storage; jobs stay queued and labelled placeholder.
export const SCREENSHOT_GATED = "gated: live capture and object storage not wired in beta local build";
const TRANSITIONS = { queued: ["capturing", "failed"], capturing: ["redacting", "failed"], redacting: ["ready", "failed"], ready: [], failed: ["queued"] };
export const REDACTION_RULES = Object.freeze([
  "Blur account balances, phone numbers, emails and booking codes before storage",
  "Crop to the board area only; never capture other tabs or notifications",
  "Strip EXIF and file metadata on ingest",
  "Retain 30 days maximum, then delete; user can delete on request",
]);
export function createScreenshotJob({ boardId, requestedBy, now = Date.now() }) {
  if (!boardId || !requestedBy) throw new Error("boardId and requestedBy required");
  return { id: `shot-${boardId}-${now}`, boardId, requestedBy, status: "queued", placeholder: true, gated: SCREENSHOT_GATED, createdAt: now, history: [{ status: "queued", at: now }] };
}
export function advanceScreenshotJob(job, next, now = Date.now()) {
  if (!TRANSITIONS[job.status]?.includes(next)) throw new Error(`invalid transition ${job.status} to ${next}`);
  return { ...job, status: next, history: [...job.history, { status: next, at: now }] };
}
