#!/usr/bin/env node
// Q101 release prep: changelog notes from Conventional Commits.
// Dry run only. It prints notes and the exact tag commands; it never
// tags, pushes or publishes. Tagging and the GitHub Release stay an
// owner step until branch rulesets and required checks are set.
import { execFileSync } from "node:child_process";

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

if (import.meta.url === `file://${process.argv[1]}`) {
  const version = process.argv[2] || "v0.1.0";
  if (!/^v\d+\.\d+\.\d+$/.test(version)) {
    console.error(`version must look like v0.1.0, got ${version}`);
    process.exit(2);
  }
  let range = "-200"; // no tag yet: cap the first notes at 200 commits
  try {
    const last = execFileSync("git", ["describe", "--tags", "--abbrev=0"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    if (last) range = `${last}..HEAD`;
  } catch { /* no tag yet: notes cover all of HEAD */ }
  const commits = execFileSync("git", ["log", "--no-merges", "--pretty=%s", ...(range.startsWith("-") ? [range, "HEAD"] : [range])], { encoding: "utf8" })
    .split("\n").filter(Boolean);
  const date = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Lagos" }).format(new Date());
  console.log(releaseNotes({ version, date, commits }));
  console.log(`Dry run: ${commits.length} commits in ${range}. Nothing tagged or published.`);
  console.log(`Owner steps: git tag -a ${version} -m "${version}" && git push origin ${version}, then create the GitHub Release from these notes.`);
}
