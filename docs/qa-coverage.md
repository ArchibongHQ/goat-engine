# Coverage measurement (QA-016)

Measured on 23 December 2026, Nigerian time, at branch head 22476308
plus the QA-016 change in this commit. Scope: the QA proof tool only,
source root `.qa`, running the QA-014 and QA-016 test modules
(`files.tests.test_qa014_flag_modes` and
`files.tests.test_qa016_coverage`, 7 tests). Result: 257 executed lines of 984 executable lines, which is 26.12 percent.

That number is line coverage for that named scope only. It is not
whole repository coverage, it is not board engine coverage, and it
must never be quoted as either. Whole suite coverage is still not
measured: the full suite is a heavy run and must be scheduled outside
board windows on a settled head, with the scope and head recorded
beside the number it produces.

In plain words, branch coverage is not measured by this tracer. The tracer is the
Python standard library line tracer (`sys.monitoring` where present),
so no new dependency was added. A branch figure needs a tool decision
from the owner before anyone quotes one.

No floor is enforced. A coverage floor is an owner decision taken
after seeing measured figures for named critical paths. Until that
decision exists, this check measures and reports only. A caller who
has an owner chosen floor can pass it explicitly:

```bash
python3 .qa/qa_proof.py coverage --source .qa \
  --tests files.tests.test_qa014_flag_modes \
          files.tests.test_qa016_coverage \
  --scope "QA proof tool only (.qa), QA-014 and QA-016 tests" \
  --out /tmp/qa-coverage.json
# Add --fail-under <owner chosen percent> only after that decision.
```

Percent means executed executable lines divided by executable lines
in the named source roots, times 100. Test files are excluded from
the source roots. The JSON report lists missed lines per file so a
reader can see exactly which lines no test in the named scope ran.
