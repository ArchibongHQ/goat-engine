# Settlement policy

One policy for every family. The slot runs at 23:59 WAT and
retries at 00:09 WAT for undecided legs only.

## Rules

1. Write once. A decided leg keeps its first grade. A second
   grade is refused and named, never overwritten.
2. Identity is exact market name plus specifier plus outcome,
   with the fixture. The same identity grades the leg that was
   booked.
3. Won and lost grade as won and lost.
4. Void grades as void. It is not a win and not a loss.
5. Abandoned grades as void once the fixture will not finish.
6. Postponed stays undecided while the fixture may still be
   played. The 00:09 retry and later slots settle it when a
   result exists. It is never guessed.
7. Every run prints one breakdown line: settled, skipped and
   not gradeable, by family.
8. Missing results fail closed. The leg stays undecided and
   named in the breakdown. No result is invented.
