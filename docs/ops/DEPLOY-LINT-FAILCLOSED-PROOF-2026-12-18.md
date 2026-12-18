# Deploy lint fail-closed proof (D17, 18 Dec 2026)

Gap: `app/scripts/lint.mjs` is the CI secret-pattern and
forbidden-term gate, and it passed bad trees. A secret in a yaml,
html, css, sql, jsx or ts file, in an uppercase-extension file, or
in a dot-env file was never read. Secret shapes it did not know,
such as an OpenSSH private key header, a GitHub token, an AWS key
id or a Slack token, passed in files it did read. An unknown file
type, a symlink, invalid UTF-8, an empty scan and extra CLI
arguments all read as clean.

Fix: the gate scans a wider explicit text set case-insensitively,
knows the wider secret shapes, and refuses unknown file types,
symlinks, non-regular files, invalid UTF-8, unreadable entries, a
zero-file scan and extra arguments. Known binary assets stay
exempt and do not count as scanned. Findings name the file and
pattern label only, never the matched value. The clean path now
prints the scanned count. No buy, vendor, phone or deploy step is
involved. This is offline CI gate prep only.

Proof: red first with the old gate copied into a temp tree, where
the yaml, html, uppercase-extension, OpenSSH, GitHub-token,
dot-env and unknown-type cases plus an extra argument all exited
0, and the new test file failed on the old code. Then green in
`app/public-app/test/deploy-lint-failclosed.test.mjs`, 7 of 7, and
the real app tree passes with 657 files scanned. Status is BUILT
until merged and rerun on main. Counts stay 34 DONE, 219 BUILT,
20 BLOCKED of 273.
