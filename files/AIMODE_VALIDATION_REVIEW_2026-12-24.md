# AI Mode accuracy and security validation review, 24 December 2026

Lane H reviewed the imported Oracle AI Mode tools and the isolated
GOAT AI Mode branch against Peter's rule: no query or agent caps, use
the data, no low-confidence tag or penalty on accepted hits, and AI
Mode fills only gaps that Sportradar, gismo or SportyBet does not
supply.

## Gaps found

1. Oracle expected-goals extraction accepts any prose figure from 0
   to 6 per match. It records no sample size, no competition, no
   season, no as-of date and no source address. A season total read
   as a per-match figure, a different competition, or last season's
   number all pass.
2. Oracle tags every expected-goals hit `google_ai` and downstream
   applies a penalty. Peter has ruled that out for GOAT consumption.
3. The GOAT branch repeats the tag and low-confidence label in the
   expected-goals table, the stats block and the shared cache.
4. Stats shape validation cannot check truth. On 24 December 2026,
   ten per-team queries returned 36 confirmed, 43 conflict and 21
   unverifiable rows out of 100. One block copied the paired team's
   opponent sequence with invented scores. Shape checks passed most
   of it.
5. Answer source addresses were accepted when they merely started
   with http. No domain check existed. Nothing may fetch an address
   from an answer, because that turns answer text into a network
   instruction and opens server-side request forgery and cache
   poisoning paths.
6. Cache replacement rules existed in parts of the GOAT branch, but
   no single check bound query, event, date, answer hash and fetch
   time together.
7. No prompt-injection rule was stated for answer text. Answer text
   is data. Structured fields only may be read from it.

## What was built

`files/aimode_validation.py` is a pure standard-library validator.
It imports nothing from the network and fetches nothing.

A record ends in one of three states:

- Accepted: the payload analysis consumes carries team, competition,
  season, sample size, expected goals for and against per match,
  metric kind and as-of date. It carries no source tag and no
  confidence field, so no penalty can attach downstream.
- Quarantined: named reasons, payload withheld, requery or another
  field fills the gap. Quarantine is not a confidence penalty. The
  record is either usable at full weight or not used.
- Not needed: Sportradar, gismo, SportyBet or a structured source
  already supplies the field. The existing value is kept and the
  answer never overwrites it.

Checks: exact team identity with every distinctive token present,
women and youth and reserve tags matching, competition and season
match, sample size stated and at least three matches, per-match
bounds of 0.05 to 3.75 and a combined bound, stated totals agreeing
with per-match values and sample size, goals estimates never
labelled as measured expected goals, at least one allowlisted https
source address with no credentials and no local or numeric host,
as-of date within fourteen days before kickoff and never after it,
extreme contradiction against gismo goals rates or reference
expected goals, cross-source disagreement above 0.35, duplicate
team records with conflicting values, instruction-like text in
structured fields, and cache writes bound to query, event, date and
answer hash with different-answer replacement refused.

The stats truth gate is included: any conflict row quarantines the
whole team block, and at least five confirmed rows with zero
conflicts are required before unverifiable rows may be kept as
context.

## Paired-fixture against per-team queries

Recommendation: two teams per expected-goals query, paired by
fixture with explicit home and away keys. One team per
recent-results query. One fixture per referee and injuries query.

Batch size here means subjects inside one query. It is not a cap on
queries, agents or pages. The same page may run many queries in
sequence and many agents may run shards in parallel.

Reasoning from evidence: a recent-results answer carries ten rows
per team, and the 24 December batch showed fluent fabrication at
that density, including one block built from the paired team's
fixtures. Expected goals carry two numbers, a sample size and
sources per team, far less text, and the fixture pair shares
competition and season context, which removes two mismatch classes.
The swap risk of pairing is real, and the validator closes it:
explicit home and away keys, exact team names, and a swapped pair
fails same-team checks on both sides. Batches above two teams have
no measured accuracy gain and raise swap, omission and truncation
risk. Before any larger batch is adopted, run a paired against
per-team comparison on at least twenty fixtures and compare
confirmed, conflict and quarantined counts. Until that evidence
exists, two is the supported size.

## Integration contract for the wiring lanes

1. Call `validate_xg_pair` or `validate_xg_record` before any
   AI Mode expected-goals value reaches the bucket, ratings, story
   selector, Arbiter evidence or report. Consume `payload` only.
   Keep `audit` with the cache for provenance.
2. Pass `existing` whenever Sportradar, gismo, SportyBet or a
   structured source already supplies the field. AI Mode fills gaps
   only.
3. Pass gismo goals rates as `reference` where they exist, so
   extreme contradictions quarantine instead of reaching analysis.
4. Run `validate_stats_truth` before any recent-results block is
   consumed. Consume confirmed rows. Context rows are labelled
   context in the census, never silently merged into form averages.
5. Run `validate_cache_write` on every cache seed, including cloud
   transcription seeds.
6. Never fetch a source address from an answer. Addresses are audit
   evidence only.
7. Add `aimode_validation.py` to the gate modules manifest import
   closure in the same change that first imports it, so run-folder
   sync and preflight cover it.

## Proof

32 tests in `files/tests/test_aimode_validation_20261224.py` pass,
covering accepted payload shape with no tag or confidence field,
existing-value protection, the real Goztepe identity failure, women
tag mismatch, competition and season mismatch, sample size, bounds,
totals consistency, goals-estimate mislabelling, stale and future
as-of dates, source allowlist and address rules, prompt injection,
gismo contradiction, cross-source disagreement, duplicate conflict,
paired and swapped fixtures, the stats truth gate, cache poisoning,
query shape and batch-size advice with no query or agent cap.

Not proven by this lane: live answer accuracy under the new query
shape, board consumption, or merge state. Those belong to the
acquisition, consumption-proof and coordinator lanes.
