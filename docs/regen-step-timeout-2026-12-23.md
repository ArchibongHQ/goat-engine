# Regeneration step timeout bound

Date: 23 Dec 2026, Nigerian time. Base commit e0017542 on main.
Branch fix/regen-e2e-bound-20261223. Worktree
~/workspace/scratch/regen-e2e-bound-20261223. The golden fixture in
that worktree is a Git LFS pointer because git-lfs is not installed
on this machine, so the real fixture was copied from the main
checkout for local runs and is never committed.

## What was seen

The suite lane stopped
test_regen_e2e.TestRegenEndToEnd.test_dry_run_promotes_verifies_reports_and_records
after the Arbiter producer subprocess had run for over seven minutes
at high CPU with no output. The question for this lane was whether
the cause was the test fixture shape, a wait on model transport, an
unbounded retry or loop, or genuine heavy work, and the job was to
bound the invocation with a named failure without skipping or
weakening any assertion.

## Diagnosis, with evidence

The cause is genuine heavy work inside the producer, made dangerous
by an invocation with no bound at all. It is not a transport wait:
the judge checker refuses at once while its live transport is not
wired, and the producer process sat in running state at high CPU,
not sleeping. It is not a retry loop: there is no retry or sleep in
the producer path. The fixture shape contributes size, because the
frozen board carries 176 bookable fixtures and a 178 megabyte events
file, but size alone does not explain the cost.

Measured on this machine on 23 Dec 2026, Nigerian time, with every
run capped by the timeout command. The producer alone, on a copy of
the proof run at the stated regeneration time of 08:47 on 2 Dec
2026, did not finish inside a 300 second cap and printed nothing.
A second capped run sampled the stack every 30 seconds. Six of the
seven samples sat in verify_bucket_packet in arbiter_card.py, which
re-serialises and hashes the whole bucket packet, called from
_fixture in arbiter_producers.py during produce_pair. Each fixture
pair verifies the full packet at least four times, once per card
lookup and once per card validation, so a 176 fixture board pays
over 700 full packet hashes, and each hash covers the raw markets
of every fixture. That is the quadratic cost. No producer or
profile process remained after either capped run.

## Board risk, stated plainly

This is a producer defect that affects the 01:00 pipeline, not only
the test. A board of this size can spend many minutes in the
producer step before it prints anything, and before this change
nothing bounded that wait, so a hung or merely very slow producer
could hold the regeneration and the board behind it without naming
itself. The bound in this lane makes that failure named and finite.
It does not make the producer fast. The verify once fix belongs in
arbiter_card.py and arbiter_producers.py, which are outside this
lane boundary and already have other lanes in them, so it is flagged
here for the coordinator instead of being edited from this lane.
Until that fix lands, the producer step should be expected to be
the slowest step of the regeneration, and the thirty minute bound
below is sized so a legitimate slow producer still finishes.

## The fix in this lane

run_step in files/regenerate_board.py now runs every regeneration
step under a named time bound. The default bound is 1800 seconds
for one step. An operator may set GOAT_REGEN_STEP_TIMEOUT_S to a
positive finite number of seconds. A malformed, zero, negative,
infinite or not a number value fails closed by name before the step
starts, because a silent fallback would restore the unbounded hang.
The step runs in its own session. On timeout the whole process
group is stopped, first with SIGTERM and then with SIGKILL after a
five second grace, so no grandchild is left burning CPU against the
next step. The failure is a RegenError naming the step, the bound,
the command and the last output, and the regeneration refuses to
continue on a hung step. A command that cannot start at all also
fails by name instead of raising a bare operating system error. A
step that finishes keeps its old shape: output is printed, a non
zero exit raises the same named failure as before, and the
consensus step keeps its existing disabled safe handling. No
Arbiter behaviour, selection rule, slip rule or Oracle code changed.
The suite preflight call in the same file still has no bound of its
own, because the suite runner queues on its own lock and the
acceptance runner already bounds it from outside. That is named
here so it is a decision, not a surprise.

## Proof

The new TestRegenStepTimeout tests in files/tests/test_regen_driver.py
prove the three error cases with small deterministic commands and
no live model call. A slow step with a grandchild times out after
one second, names the Arbiter step and the bound, carries its last
output, and leaves no grandchild running. A missing command fails
by name. A malformed bound fails closed before the step runs, for
the values soon, 0, -5, inf and nan. A fast step and a failing step
keep their old shape. The neighbouring regeneration driver tests
pass with them: 12 tests in 2.294 seconds on 23 Dec 2026.

The named end to end test then ran on this head under an 1800
second outer cap, starting 23:02:19 Nigerian time on 23 Dec 2026.
It completed in 644 seconds. The producer step finished inside its
bound, the final slip rebuild ran, and the report step withheld the
frozen board on board completeness, exactly as the test expects up
to that point. The test then failed one older assertion: it pins
the failed release gate checks as board completeness, freshness and
zero threshold violating slip legs, while this run failed board
completeness only. Several release gate and slip changes landed
after the commit that last pinned those three checks, so the pin
and the gate have drifted apart on main. This lane does not re-pin
that assertion, because shrinking the expected failed set would
weaken the pin without proof from the gate lane that freshness and
threshold legs should now pass on this frozen board. It is flagged
here for the coordinator and the gate lane. No assertion in that
test was changed, skipped or weakened by this lane. Only its module
note now records the measured producer cost and the bound each
real step runs under. The neighbouring
TestStrongestFiveFallbackLabel test in the same module passes in
6.240 seconds. No regeneration step process remained after either
run.

How to rerun the fast proof:

```bash
cd files/tests
timeout --signal=TERM --kill-after=10s 240s python3 -m unittest test_regen_driver
```

How to rerun the named end to end test, capped:

```bash
cd files/tests
timeout --signal=TERM --kill-after=15s 1800s python3 -u -m unittest test_regen_e2e.TestRegenEndToEnd.test_dry_run_promotes_verifies_reports_and_records -v
```
