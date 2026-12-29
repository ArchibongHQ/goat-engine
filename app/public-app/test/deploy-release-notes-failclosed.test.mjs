// D15: release-notes dry run must fail closed. It prints the exact
// owner tag steps, so a version that already has a tag, a range with
// no releasable commits, a dirty tracked tree, extra arguments or a
// non-canonical version must never produce those steps. Offline
// only: a temp git repo, no tag, push, vendor or deploy step runs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../../../scripts/release-notes.mjs", import.meta.url));

function git(cwd, args) {
  return execFileSync("git", ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", ...args], {
    cwd, encoding: "utf8",
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "Test", GIT_AUTHOR_EMAIL: "test@example.invalid",
      GIT_COMMITTER_NAME: "Test", GIT_COMMITTER_EMAIL: "test@example.invalid",
    },
  });
}

function makeRepo(t) {
  const dir = mkdtempSync(join(tmpdir(), "goat-release-notes-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  git(dir, ["init", "-q", "-b", "main"]);
  writeFileSync(join(dir, "a.txt"), "one\n");
  git(dir, ["add", "a.txt"]);
  git(dir, ["commit", "-q", "-m", "feat(app): first thing"]);
  return dir;
}

function run(dir, args) {
  const r = spawnSync(process.execPath, [script, ...args], { cwd: dir, encoding: "utf8" });
  return { code: r.status, out: r.stdout || "", err: r.stderr || "" };
}

test("clean repo with releasable commits prints notes and tag steps, creates no tag", (t) => {
  const dir = makeRepo(t);
  const { code, out } = run(dir, ["v0.1.0"]);
  assert.equal(code, 0, out);
  assert.match(out, /### Features\n- first thing \(app\)/);
  assert.match(out, /Owner steps:/);
  assert.equal(git(dir, ["tag", "--list"]).trim(), "");
});

test("existing tag for the version refuses and prints no tag steps", (t) => {
  const dir = makeRepo(t);
  git(dir, ["tag", "v0.1.0"]);
  const { code, out, err } = run(dir, ["v0.1.0"]);
  assert.notEqual(code, 0);
  assert.doesNotMatch(out, /Owner steps:/);
  assert.match(err, /already exists/);
});

test("empty range since the last tag refuses and prints no tag steps", (t) => {
  const dir = makeRepo(t);
  git(dir, ["tag", "v0.0.9"]);
  const { code, out, err } = run(dir, ["v0.1.0"]);
  assert.notEqual(code, 0);
  assert.doesNotMatch(out, /Owner steps:/);
  assert.match(err, /no releasable commits/);
});

test("dirty tracked tree refuses and prints no tag steps", (t) => {
  const dir = makeRepo(t);
  writeFileSync(join(dir, "a.txt"), "changed but uncommitted\n");
  const { code, out, err } = run(dir, ["v0.1.0"]);
  assert.notEqual(code, 0);
  assert.doesNotMatch(out, /Owner steps:/);
  assert.match(err, /dirty/);
});

test("extra arguments and non-canonical versions refuse", (t) => {
  const dir = makeRepo(t);
  for (const args of [["v0.1.0", "extra"], ["v01.0.0"], ["v1.02.3"], ["1.0.0"]]) {
    const { code, out } = run(dir, args);
    assert.notEqual(code, 0, args.join(" "));
    assert.doesNotMatch(out, /Owner steps:/);
  }
});
