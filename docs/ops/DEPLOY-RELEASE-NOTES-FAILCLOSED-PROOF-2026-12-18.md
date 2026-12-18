# Deploy release-notes fail-closed proof (D15, 18 Dec 2026)

Gap: `scripts/release-notes.mjs` is the release dry run. It prints
the notes and the exact owner tag steps, and it printed those steps
in every bad state. A version whose tag already exists, a range
with no releasable commits since the last tag, a dirty tracked
tree whose changes would ride along unnoted under a tag cut from
HEAD, extra arguments, and a non-canonical version such as v01.0.0
all produced a clean-looking dry run with tag steps attached.

Fix: the dry run refuses before printing any tag step when the
version is not canonical semver, when extra arguments are given,
when the tag already exists, when tracked files are dirty, when
git cannot answer, or when the range holds no releasable commits.
The clean path is unchanged: notes, dry-run line, owner steps, and
still nothing tagged, pushed or published. No buy, vendor, phone
or deploy step is involved. This is offline release prep only.

Proof: red first in
`app/public-app/test/deploy-release-notes-failclosed.test.mjs`,
where the existing-tag, empty-range, dirty-tree and bad-argument
cases all exited 0 with tag steps. Then green with each refused
and the clean temp repo still printing notes and creating no tag.
Status is BUILT until merged and rerun on main. Counts stay
34 DONE, 219 BUILT, 20 BLOCKED of 273.
