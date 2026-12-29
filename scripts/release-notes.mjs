#!/usr/bin/env node
// Q101 release prep: changelog notes from Conventional Commits.
// Dry run only. It prints notes and the exact tag commands; it never
// tags, pushes or publishes. Tagging and the GitHub Release stay an
// owner step until branch rulesets and required checks are set.
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";

const GROUPS = [
  ["feat", "Features"], ["fix", "Fixes"], ["perf", "Performance"],
  ["docs", "Docs"], ["refactor", "Refactors"], ["test", "Tests"],
  ["chore", "Chores"], ["ci", "CI"], ["build", "Build"],
];

export function releaseNotes({ version, date, commits }) {
  const buckets = new Map(GROUPS.map(([, label]) => [label, []]));
  const other = [];
  for (const subject of commits) {
    const s = String(subject).trim();
    if (!s || s.startsWith("Merge ")) continue;
    const m = /^(\w+)(?:\(([^)]+)\))?!?:\s*(.+)$/.exec(s);
    const label = m && GROUPS.find(([type]) => type === m[1])?.[1];
    if (label) buckets.get(label).push(m[2] ? `${m[3]} (${m[2]})` : m[3]);
    else other.push(s);
  }
  const lines = [`## ${version} - ${date}`, ""];
  for (const [, label] of GROUPS) {
    const items = buckets.get(label);
    if (!items.length) continue;
    lines.push(`### ${label}`, ...items.map((i) => `- ${i}`), "");
  }
  if (other.length) lines.push("### Other", ...other.map((i) => `- ${i}`), "");
  return lines.join("\n").trimEnd() + "\n";
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const fail = (message) => { console.error(message); process.exit(2); };
  if (process.argv.length > 3) fail("usage: node scripts/release-notes.mjs [v0.1.0]");
  const version = process.argv[2] || "v0.1.0";
  // Canonical semver only: v01.0.0 and v1.0.0 would be two tags for
  // one release, so leading zeroes refuse instead of printing steps.
  if (!/^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) {
    fail(`version must look like v0.1.0, got ${version}`);
  }
  const git = (args) => {
    try {
      return execFileSync("git", args, { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    } catch { return null; }
  };
  // Fail closed before printing tag steps: the tag must not exist
  // yet, and uncommitted tracked changes must not ride along
  // unnoted under a tag cut from HEAD.
  if (git(["rev-parse", "--verify", "--quiet", `refs/tags/${version}`]) !== null) {
    fail(`tag ${version} already exists; pick the next version`);
  }
  const dirty = git(["status", "--porcelain", "--untracked-files=no"]);
  if (dirty === null) fail("git status failed; run inside the repository");
  if (dirty) fail("dirty tracked tree; commit or stash before release notes");
  let range = "-200"; // no tag yet: cap the first notes at 200 commits
  const last = git(["describe", "--tags", "--abbrev=0"]);
  if (last) range = `${last}..HEAD`;
  const log = git(["log", "--no-merges", "--pretty=%s", ...(range.startsWith("-") ? [range, "HEAD"] : [range])]);
  if (log === null) fail("git log failed; run inside the repository");
  const commits = log.split("\n").filter((s) => s.trim() && !s.startsWith("Merge "));
  if (!commits.length) fail(`no releasable commits in ${range}; nothing to release`);
  const date = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Lagos" }).format(new Date());
  console.log(releaseNotes({ version, date, commits }));
  console.log(`Dry run: ${commits.length} commits in ${range}. Nothing tagged or published.`);
  console.log(`Owner steps: git tag -a ${version} -m "${version}" && git push origin ${version}, then create the GitHub Release from these notes.`);
}
