# Flaky test register (QA-017)

Flaky rate: unknown. No recorded per test outcome history was found
in the audit records on 23 December 2026, Nigerian time, so no rate
is quoted here. A rate of zero would be invented, and this register
does not invent numbers.

From now on, every suite run that anyone quotes records one outcome
row per test: test identifier, outcome (pass, fail, skip, or error),
branch head, and time in Nigerian time. The analyser measures the
rate from those rows. A test that both passes and fails on the same
head is flaky by the definition in the analyser.

```bash
python3 .qa/qa_proof.py flake-analyse --input outcomes.jsonl
# Each line: {"test": "...", "outcome": "pass", "head": "..."}
```

Rules that keep the evidence honest:

- A failure followed by a pass on rerun is recorded as flaky with
  both outcomes kept. Rerun until green, with the failure discarded,
  is forbidden as a merge habit because it destroys this evidence.
- Quarantine needs a named owner and an expiry date in the table
  below. A quarantined test keeps running in non blocking mode; it
  is never deleted or silently skipped to get green.
- Causes are separated when recorded: timing, concurrency, shared
  file, shared port, and head movement each have a different fix.
  Head movement and environment faults belong to QA-012.
- An expired quarantine row fails the register check until a person
  renews it with a named owner or removes the quarantine.

Quarantined tests: none evidenced on 23 December 2026. The table is
empty on purpose; the first real quarantine adds a row here in the
same change that quarantines the test.

| Test | Owner | Expiry | Cause class | Non blocking run |
|---|---|---|---|---|
