# Lane Brief Template

Every lane brief starts from the directive registry, not from a summary.
Copy this shape, replace the example rows with the rows your lane serves,
and run the lint before dispatch:

    python3 scripts/brief_lint.py path/to/brief.md

The lint fails a brief with no registry rows, a paraphrased quote, a
fabricated quote for a verbatim unknown row, a missing artefact field, or
a summary that is not labelled non-authoritative. A brief that fails does
not dispatch. Fix the brief, never weaken the lint.

## Example brief that passes

Registry rows: D04, D01
> [D04 exact] "it is extremely important that we fix 3 odds because new user signs up depends on it"
> [D01 verbatim unknown] Unknown verbatim. Recorded substance only, not Peter words.
Artefact field (D04): slips.json three_odds legs and code, Free Trial reveal record
Artefact field (D01): slips.json native_invocation_stamp
Summary (non-authoritative): Lane owner, purpose in plain words, starting
truth with artefact evidence, work scope, what must never happen, proof
owed, merge and heavy gate serialisation, skills with paths, report shape.
The summary explains the work. The quoted registry rows govern it. Where
the two disagree, the quote wins and the disagreement is reported, never
silently resolved in favour of the summary.

## Rules the template carries

One, quote each cited row character for character from
docs/directive-registry.json, or declare verbatim unknown in the exact
words the lint expects. Two, name the artefact field for each row, copied
from the registry, so done means reflected in that field and not merely
present in code. Three, label every summary non-authoritative. Four, cite
the superseding row beside any superseded row. Five, coordinator verifies
the artefact field after the lane reports, never the lane claim alone.
