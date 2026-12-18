# OpenAPI check fail-closed proof (A30, 18 Dec 2026)

Gap: `app/scripts/check-openapi.mjs` is the Q109 gate that the
public app OpenAPI document matches the routes the server serves.
Run through a symlink, its entry check compared raw path strings,
never matched, and the process exited 0 in silence. That reads as
a pass with nothing checked. Extra CLI arguments were ignored
while the gate printed ok, so a mistyped invocation still passed.
A missing or non-string server source was coerced to text and
judged as a string nobody served. And a server route written with
double quotes or a template literal was invisible to the drift
scan, which reads single-quoted literals only, so an undocumented
route could ship under a green gate.

Fix: the entry check compares real paths, so a symlink invocation
runs the gate and prints its verdict. Extra arguments refuse with
a usage line and exit 2. A missing, empty or non-string server
source returns a named problem instead of a coerced judgement. A
route literal in double quotes or a template literal is named as
a problem the drift check cannot see, until it is written in the
single-quoted form the scan reads. An unreadable server source
exits 1 with a plain line instead of a stack trace. The clean
path is unchanged: the real server source still passes with zero
drift. No buy, vendor, phone or deploy step is involved. This is
an offline gate only.

Proof: red first in `app/tests/openapi-check-failclosed.test.mjs`,
where the missing-source, unseen-literal, extra-argument and
symlink cases failed and only the real-source case passed (5
tests, 1 pass, 4 fail). Then green (5 tests, 5 pass), and the CLI
still exits 0 on the real tree while a bogus argument exits 2.
Status is BUILT until merged and rerun on main. Counts stay
34 DONE, 219 BUILT, 20 BLOCKED of 273.
