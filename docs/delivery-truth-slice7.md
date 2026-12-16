# Delivery truth, Slice 7 (15 Dec 2026 WAT)

Delivery counts only when the record proves the current board went
out. Four vacuous-ok paths are closed:

1. Freshness. A withheld notice covers an expected channel only
   when the notice itself is fresh for this board. A stale notice
   from an earlier board no longer covers a fresh board.
2. Fingerprint. Completeness accepts expected artefact hashes,
   keyed by channel kind and family. A fresh SENT entry with no
   hash is FINGERPRINT_MISSING. A hash for another artefact is
   FINGERPRINT_MISMATCH. Pipeline health supplies the current
   hashes from the run folder, so a sent old board cannot satisfy
   the new board.
3. Immediate recording. WhatsApp and main board records require
   the sent source file, so every record carries a hash. The daily
   cron wording requires recording immediately after WhatsApp
   delivery is verified, in the same turn. Main chat keeps its one
   presentation recording owner. The WhatsApp withheld fixtures
   notice is always written to disk so it can be the source file.
4. Checklist withhold. A checklist with a missing or mismatched
   board fingerprint is a blocking gate failure named
   checklist-fingerprint, so the withheld page is emitted. The
   report never renders an unfingerprinted checklist as current.
   rep-deliver and wa-deliver PENDING alone do not withhold before
   delivery, matching the final checklist gate.

Saved cron sync is scripted in files/sync_saved_crons.py. It is a
dry run by default. It syncs body only and preserves live
frontmatter byte for byte. It refuses repo-only bodies, name
mismatches, schedule mismatches, and unparseable frontmatter.
Apply only after the dry run plan is read. The disk copy sync does
not by itself prove the scheduler saved body changed; verify the
saved job body after applying.

Directive trace: D-DELIVERY-TRUTH-2026-12-15 and
D-CHECKLIST-WITHHOLD-2026-12-15 are registered as live, proven by
the delivery completeness artefact and the checklist fingerprint
artefact, never by code presence.

Slice G (16 Dec 2026) closes three more vacuous paths. A supplied
fingerprint map binds every family: a missing current artefact
file is FINGERPRINT_MISSING, never a pass for an older SENT, and
the latest fresh SENT per family decides, so an older matching
send cannot hide a newer mismatched re-send. Candidate package
files for one family accept any candidate hash present. Telegram
codes text refuses a codes.json date that disagrees with the
build date, a stale booking code, and booked leg counts that
disagree between the booking file and codes.json; the codes.json
booked count is used when the booking file is absent. A Telegram
send refuses an artifact label naming a different family from
the file sent.

Adversarial review of Slice G (16 Dec 2026) closed five more
paths. Latest SENT ordering parsed timestamps as text, so a
re-send later in absolute time with a smaller local-time string
hid behind an older matching send; ordering now parses offsets
and breaks same-second ties by attempt number. A withheld
notice hid a fingerprint mismatch when no board time was
supplied; it no longer covers a fingerprint failure. Candidate
package files accepted every hash present, so a stale main
package satisfied a fresh board; fingerprints now bind the
first candidate present, the file the sender would pick now.
The Telegram codes builder bound codes.json to the build date
but not slips.json, verdicts.json or the booking file, and
printed a coded slip with zero or over 50 booked legs; dated
artefacts must now agree with the build date and a coded slip
must book 1 to 50 legs. The artifact family check allowed a
board label over an unclassifiable file and a correction label
over a board file, and the two wrapper senders never called it
at all, one of them recording no content hash; both wrappers
now validate and record proof, and when either side names a
board family both sides must name the same family, with display
filenames classifying as their family.
