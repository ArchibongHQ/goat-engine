# Flag modes, in plain words (QA-014)

The test suite has two flag environment modes, called off and on.
They do not prove two different behaviours.

Here is why. The on mode exports the board rollout flags, then the
suite runner in `files/tests/run_tests.py` removes those flags from
the environment before it discovers any test. That removal is on
purpose. It keeps the suite the same no matter what a caller exported
in their shell. The cost is that both modes run the
same canonical suite, with the rollout flags unset.

So the honest claim is this one sentence. The on mode proves the
suite result is identical under a board flag environment. It is not
distinct flag-on proof, and nobody should quote "both modes green"
as if flag-on code paths ran suite-wide.

Flag-on behaviour is covered only where a test pins its own flag
inside the test, for example with `mock.patch.dict`. The command
below counts those pinned references flag by flag, by scanning test
lines. It is a scan, not proof of absence, so a zero means "none
found by this scan" and needs a human check before anyone relies
on it.

```sh
python3 .qa/qa_proof.py flag-audit --root .
```

Measured on 23 December 2026 at base `2ae7bc30`, before this change
landed, the scan found:

| Flag | Test files | References | Pinned references |
| --- | ---: | ---: | ---: |
| GOAT_PHASE1_NEW_FAMILIES | 3 | 6 | 5 |
| GOAT_PHASE2_STORY_FIRST | 22 | 90 | 64 |
| GOAT_PHASE4_PRICE_BLIND_RANKING | 10 | 26 | 19 |
| GOAT_PHASE5_VERIFIER_FOLDIN | 1 | 1 | 0 |
| GOAT_PHASE7_OBJECTIVE | 7 | 20 | 12 |
| GOAT_BATCHC_CORNERS_NB | 10 | 46 | 41 |

One gap stands out. `GOAT_PHASE5_VERIFIER_FOLDIN` has no internally
pinned flag-on test found by the scan. Its only test reference is a
name in a rollout flag list. Until a pinned test exists, flag-on
behaviour for that flag is unproven, and reports must say so.

What changed in this fix:

1. The check output in `.qa/qa_enforcement.py` now prints the honest
   label for each mode instead of "flags on" and "flags off".
2. `qa.toml`, `AGENT-QA.md` and the gate script comment say the same
   thing in the same words.
3. The flag audit command above makes the pinned counts repeatable
   instead of a one-off claim in a report.

What did not change: the environment values stay `off` and `on`, so
existing commands keep working. A true flag-on run that keeps the
flags in place suite-wide is a larger harness change. It needs a
named owner decision first, because tests that assert legacy
behaviour with flags unset would need review one by one. That
decision is not taken here, and this document must not be read as
if it were.
