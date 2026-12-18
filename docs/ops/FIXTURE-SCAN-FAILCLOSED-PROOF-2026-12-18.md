# Fixture-code scan fail-closed proof (A29, 18 Dec 2026)

Gap: `app/scripts/scan-fixture-codes.mjs` guards against real
booking codes landing in fixtures, tests and READMEs. It reported
clean for a tree with no in-scope files at all, so an empty or
wrong root passed the gate with nothing judged. It also skipped
in-scope files whose names it did not expect: an extensionless
README, an uppercase extension, and source extensions such as
`.cjs`, `.mts`, `.css`, `.svg` and `.sh` were never read. A symlink
was followed wherever it pointed, including outside the tree or
back into it, and extra CLI arguments were ignored while the gate
printed clean.

Fix: the scan counts the files it judges and refuses to report
clean when that count is zero. The text-file list covers the
missing source extensions, matches extensions case-insensitively,
and reads an extensionless README. Any symlink in the tree is
refused by name instead of being followed or skipped, and the CLI
refuses extra arguments with a usage line and exit 2. The clean
path is unchanged: synthetic codes still pass, a planted
real-looking code still reports file and line only, and the real
app tree still scans clean under the wider scope. No buy, vendor,
phone or deploy step is involved. This is an offline gate only.

Proof: red first in `app/tests/fixture-scan-failclosed.test.mjs`,
where the empty-tree, skipped-extension, symlink and
extra-argument cases all passed clean (4 tests, 0 pass, 4 fail).
Then green, together with the existing fixture-code tests
(7 tests, 7 pass), and the CLI still exits 0 on the real tree.
Status is BUILT until merged and rerun on main. Counts stay
34 DONE, 219 BUILT, 20 BLOCKED of 273.
