# Endpoint production caller design, PR1183 prep

Date: 29 December 2026, Nigerian time, WAT, Africa/Lagos.
Status: census caller prepared on the census caller prep branch stacked
on marker survival. No cron body runs it yet, nothing is merged or live.
Landing PR1183 with the manifest recount proves the census library and
its sync membership. It does not prove endpoint consumption in the
daily pipeline, Tier 1, or Tier 2.

## What exists

Thirteen family wrappers, one per restored family, each calling the
shared endpoint_family_census contract with its named weight, effect
and closed lawful unavailable list. endpoint_consumption_census counts
present, consumed and affected per family from coverage, verdict
contribution rows and explicit endpoint_family_reads reader markers.
endpoint_reattach is a stage entry point that re-attaches late
producer records after the last producer and before enrichment and
analysis. endpoint_pipeline_wiring refuses by name when attach
predates a producer artefact, a stage artefact is missing, or a
family consumed zero without a lawful unavailable reason.

## Caller sequence, one owner per stage

1. Producers first. Existing producer stages write
   restored_endpoint_records.json, msport_comparison.json and
   consensus.json in the run folder. No new fixture source is added.
   SportyBet Nigeria remains the only fixture universe.
2. Re-attach second. The pipeline caller runs
   files/endpoint_reattach.py RUN_FOLDER RUN_DATE after the last
   producer and before enrichment and analysis, replacing the early
   attach inside acquire.py as the coverage of record. The early
   attach stays as a first pass only. The re-attach stamp, present
   counts before and after, zero families named with missing reasons,
   producer faults and refused family names, is written beside
   restored_endpoint_coverage.json.
3. Reader markers during analysis. The selector path that actually
   reads a family context writes endpoint_family_reads naming that
   family on the verdict, and decision families write their
   decision_source_contributions row at the exact named weight.
   Copied context without a reader marker never counts as consumed.
   A stamp is not consumption.
4. Census third. After verdicts exist and before report build, the
   caller imports the thirteen wrappers and
   endpoint_consumption_census, runs each family census over events,
   verdicts by Sportradar event identifier, ablation rows where the
   family claims an effect, and unavailable reasons from the family
   closed list only. It writes endpoint_consumption_census.json
   bound to the board generation identity.
5. Stage order and verdict gate. The caller runs
   endpoint_pipeline_wiring.check_stage_order on the run folder and
   check_census_verdict on the census before booking. A refusal is
   named on the board face with the family and reason. A silent zero
   family never ships behind a green attachment count.
6. Report face. build_report.py prints the census line per family,
   present, consumed and affected, with unavailable reasons named.
   Unavailable data prints Not publicly available, weight zero, and
   is never invented. Arrival, attachment, consumption and effect
   stay four separate numbers.

## Manifest membership

endpoint_reattach.py sits in core modules because it is a stage entry
point a caller runs. The sixteen closure modules are the thirteen
wrappers plus endpoint_family_census.py,
endpoint_consumption_census.py and endpoint_pipeline_wiring.py.
Recount on live main df047c91: 55 core plus 380 import closure equals
435 unique names, overlap zero, duplicates zero. The census caller prep
adds endpoint_census_caller.py to core: 56 core plus 380 closure equals
436 unique names on that branch. At the serial slot
the recount is redone against the actual predecessor, because queue
positions ahead of endpoints change the base count. The formula is
core plus one, closure plus sixteen, never a copied total.

## Blockers before wiring counts as proven

- Reader marker producer: built on the reader markers prep branch
  stacked on this design. The selector stamps endpoint_family_reads
  before any early return, context families only on identity
  evidence inside the present value, decision and audit families
  only on a lawful extracted vote, and the same extracted votes are
  applied to legs so contribution rows name the exact named weight,
  with the applied weight scaled only under the existing total cap.
  It is branch only until the serial slot lands it. Marker
  survival is prepared on the marker survival prep branch stacked
  on the reader defects head: goat_merge copies the four marker
  fields atomically from the story verdict to the merged board
  verdict, an empty marker list replaces a stale final record, a
  pre-marker story verdict invents no record, and the Arbiter
  slim verdict key list carries the same four fields. That prep
  proves survival in targeted tests only. It does not wire the
  census caller, the re-attach stage order, or any cron body,
  and the serial slot still owes fresh review, scanner, exact
  suite proof, and a fresh board before consumption counts as
  proven in the pipeline.
- Census caller: endpoint_census_caller.py runs the thirteen wrappers
  over events.json and verdicts.json, derives the generation identity
  from the verdict rows (the real envelope may carry no top level
  generation field), requires the expected identity from an
  independent record, binds events, verdicts and the recorded fixture
  universe to one population, writes the census artefact bound to
  that generation, refuses empty, missing, unreadable, duplicate or
  malformed identity, population mismatch and generation mismatch
  artefacts by name, then runs stage order and census verdict gates
  with a nonzero exit on any refusal. Branch only, targeted tests
  only, not wired into any job.
- Cron stage order: saved job bodies do not run the re-attach stage,
  the census caller or the census gate yet. Body changes go through
  the cron sync gates with readback, never a hand edit.
- Unavailable reason source: each family zero needs a lawful reason
  from its closed list recorded at run time, with evidence. A reason
  is never a bypass and no substitute record takes a family name.
- Generation binding: the census artefact must bind to the same
  board generation as the verdicts it counts, or a stale census
  could pass a fresh board.
- Proof owed in slot: targeted family and manifest tests below load
  ceiling, fresh and security review of the combined patch, scanner,
  exact suite in the sole heavy slot or sharded CI proof, isolated
  one fixture run showing re-attach, reader marker, census and gate
  in order, then a fresh board. Targeted tests were held in this
  prep lane because load was above the ceiling of 8.
