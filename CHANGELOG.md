# Changelog

Owner: Peter Archibong (ArchibongHQ)

Plain words, newest first. Notes for a release come from
`node scripts/release-notes.mjs vX.Y.Z`, which groups Conventional
Commits and prints a dry run. It never tags or publishes by itself.

## Unreleased

- Release gate wiring: the report build runs the Slice D
  release gate before slips.json is rewritten, fail closed
  with a WITHHELD page on failure, and the daily pipeline
  builds the report at step 7B before booking at step 8.

- Board copy carries the approved labels: Slip Score
  (provisional) explained on the slip row and in the Telegram
  notes, P4 as Short 5 by Slip Score (provisional), and the
  trial label on P1 to P7 slips.
- Long-odds slips link to the accumulator variance explainer.
- Settings can export and delete stored conversations.
- Alert dispatcher records severity routing locally until a channel
  is wired at deploy.
- Screenshot import fixtures prove the local vision contract.
