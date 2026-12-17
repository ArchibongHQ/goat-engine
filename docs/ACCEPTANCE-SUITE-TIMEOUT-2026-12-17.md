# Acceptance suite timeout cause, 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice fixes a board gate cause. It moves no item to done, because
done still means live-proven on a surface a subscriber can open.

## What the record showed

The live recorded suite result on 17 Dec 2026 was a FAIL with the
cause "suite timeout after 900s", exit 124, recorded 08:10 WAT.
Two things made that cause hard to act on.

First, the 900s clock covered everything. Since the suite lock
landed, one full suite runs at a time and later suites queue. A
suite step could spend most or all of its 900s waiting for the
lock, fail before it started, and still be recorded as a plain
suite timeout. The record could not say whether the suite was
slow or merely queued.

Second, a timeout stopped only the runner parent. Its worker
processes kept running, orphaned, and stacked against the next
suite on the same box. That made the next run slower and the
next timeout more likely.

## What changed

- The runner prints a queued line when it has to wait for the
  suite lock, and a started line with worker and module counts
  when execution begins.
- Acceptance starts the 900s execution clock at the started
  line. Queue wait has its own 1800s cap. The two timeouts
  record different causes: queue timeout means the suite never
  started, execution timeout means it started and did not
  finish.
- A timeout of either kind kills the whole process group,
  workers included, so nothing is left running behind it.

## What did not change

The execution cap is still 900s. Both timeouts are still a real
FAIL with exit 124, recorded under the board and code hash. The
withheld gate is untouched. Nothing here lets a board ship on a
suite that did not finish.

## Honest limit

This does not make the suite itself faster. If execution alone
passes 900s on a quiet box, the step still fails, now with a
cause that says so plainly. Shard balance and suite runtime are
the next lever if that record appears.

## Proof commands

python3 -m unittest tests.test_acceptance_suite_timeout tests.test_run_tests_parallel tests.test_acceptance_temp_fallback
