# Booking regen time string fix, implementation log

Written 23 December 2026 at about 22:56 Nigerian time, before
the 01:00 Nigerian time pipeline run on 24 December 2026.

This lane worked in the fresh worktree
`~/workspace/scratch/booking-regen-time-fix-20261223` on the
branch `fix/booking-regen-time-20261223`, taken from main at
commit e0017542. The machine has no git-lfs installed, so the
fresh checkout first failed at the 176 megabyte golden master
fixture and left a small pointer file in its place. The real
fixture was copied from the main checkout and marked
skip-worktree in this worktree, so it is never committed.

## What was wrong

The booking command line supplies the regen time as text.
Every consumer in the slip builder parsed that text first,
except fixture coverage completion, which added a timedelta
to the raw value inside its booking safety fallback. That
raised a type error on the main booking path whenever the
regen time was given as text and the fallback reached a
dated verdict. Four regen wiring tests in the booking driver
failed in setUp for this reason, which the early suite lane
recorded in its classification note.

The failing test was reproduced on the unmodified code first.
It failed with the same type error at the buffer arithmetic
line in `_complete_fixture_coverage`.

## What changed

The slip builder parser is now the single boundary for regen
and booking times. Text with an offset parses as written. A
naive value, written without an offset, reads as Nigerian
time, which matches the slip contract parser that pins the
same rule. A datetime object passes through unchanged, and
None still disables the kickoff buffer. Text that does not
parse fails closed with a named invalid regen_time error. It
never falls back to a default time, because a wrong regen
time would quietly admit fixtures that have already kicked
off. Fixture coverage completion parses its regen time once
at entry, before the buffer arithmetic, and parses each
kickoff through the same boundary.

No selection rule, slip category, overlap rule, odds rule or
Arbiter rule changed. This is a parse fix only.

One test expectation moved with a named reason in the test.
The allocation fix merged at f49dab2c on 23 December 2026,
after that expectation was written, moved the frozen thin
board so Bold 20 books five legs and Banker Treble ships
empty. The regen time crash hid the move because the test
never reached those assertions on main. A minimal parse only
change reproduced the identical board, which proves the move
came from the merged allocation fix and not from this lane.
The assertion strength is unchanged. One booked core slip
must journal under its display name, and one empty core slip
must journal nothing.

## Proof

The four named regen wiring tests pass. Five new regression
tests drive the real coverage completion path with the
command line shape and cover text with an offset, naive text
read as Nigerian time, a datetime object unchanged, None
disabling the buffer, and invalid text failing closed with
the named error. Neighbouring booking driver, coverage and
slip contract tests pass in the same run. Exact counts and
the exact head commit are in the lane report to the serial
gate, which owns the merge. This lane did not merge, did not
run a booking and did not deliver anything.
